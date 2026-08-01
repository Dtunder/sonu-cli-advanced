import os
import json

import tools
from skills_manager import SkillsManager
from process_manager import ProcessManager
from memory_manager import MemoryManager
from context_compressor import compress_openai_messages, count_openai_message_tokens



def _preserved_reasoning_fields(message):
    """Extract opaque provider reasoning fields without normalizing their content."""
    fields = {}
    for name in ("reasoning_content", "reasoning", "reasoning_details"):
        value = getattr(message, name, None)
        if not value:
            continue
        if name == "reasoning_details" and isinstance(value, list):
            value = [
                item.model_dump(exclude_none=True) if hasattr(item, "model_dump") else item
                for item in value
            ]
        elif hasattr(value, "model_dump"):
            value = value.model_dump(exclude_none=True)
        fields[name] = value
    return fields


def _serialize_assistant_message(message):
    """Serialize the complete provider response for preserved-history models."""
    if hasattr(message, "model_dump"):
        data = message.model_dump(mode="json", exclude_unset=True)
    else:
        data = {
            key: value
            for key, value in vars(message).items()
            if not key.startswith("_") and value is not None
        }
    data["role"] = "assistant"
    return data


class OpenAICompatibleAgent:
    def __init__(self, provider_name, model, sonu_client):
        self.provider_name = provider_name
        self.model = model
        self.sonu_client = sonu_client

        import providers
        prov_info = providers.get_provider(provider_name)
        if not prov_info:
            raise ValueError(f"Provider {provider_name} unbekannt.")

        if prov_info["env_var"] is not None:
            api_key = os.getenv(prov_info["env_var"])
            if not api_key:
                raise ValueError(f"Kein API-Key fuer {provider_name} in .env ({prov_info['env_var']}) gefunden.")
        else:
            api_key = "dummy-key-for-local"

        headers = {}

        from openai import OpenAI
        self.client = OpenAI(
            api_key=api_key,
            base_url=prov_info["base_url"],
            default_headers=headers,
            timeout=60.0,
            max_retries=1,
        )

        self.messages = []
        self._build_system_message()

    def _build_system_message(self):
        # Basis-System-Prompt aus dem SonuClient importieren (dort in SYSTEM_INSTRUCTION definiert)
        from sonu_client import SYSTEM_INSTRUCTION
        active_instruction = SYSTEM_INSTRUCTION
        
        delegated_job = os.getenv("SONU_DELEGATED_JOB") == "1"
        if not delegated_job and self.sonu_client.skills_mgr.active_skill:
            try:
                skill_content = self.sonu_client.skills_mgr.activate_skill(self.sonu_client.skills_mgr.active_skill)
                active_instruction += (
                    f"\n\n=== ERWÄHLTE EXPERTEN-SKILL-REGELN ({self.sonu_client.skills_mgr.active_skill}) ===\n"
                    f"{skill_content}\n"
                )
            except Exception:
                pass
                
        mem_context = (
            ""
            if delegated_job
            else self.sonu_client.memory_mgr.load_memory(os.getcwd())
        )
        full_sys_prompt = (
            f"{active_instruction}\n\n"
            f"=== ERMITTELTER SYSTEMKONTEXT (4-EBENEN-GEDÄCHTNIS) ===\n"
            f"{mem_context}\n"
        )
        
        sys_msg = {"role": "system", "content": full_sys_prompt}
        if not self.messages:
            self.messages = [sys_msg]
        else:
            self.messages[0] = sys_msg

    def sync_history(self, gemini_history):
        if not gemini_history:
            return
        
        self._build_system_message()
        for content in gemini_history:
            role = content.role
            openai_role = "user" if role == "user" else "assistant"
            
            parts = getattr(content, "parts", [])
            if not parts:
                continue
                
            is_tool_response = False
            for part in parts:
                if getattr(part, "function_response", None):
                    is_tool_response = True
                    break
            
            if is_tool_response:
                for part in parts:
                    fr = getattr(part, "function_response", None)
                    if fr:
                        tc_id = getattr(fr, "id", None) or f"call_{fr.name}"
                        # Check response content
                        resp_val = fr.response
                        if isinstance(resp_val, dict) and "result" in resp_val:
                            resp_val = resp_val["result"]
                        self.messages.append({
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "name": fr.name,
                            "content": str(resp_val)
                        })
            else:
                text_parts = []
                tool_calls = []
                for part in parts:
                    if getattr(part, "text", None):
                        text_parts.append(part.text)
                    elif getattr(part, "function_call", None):
                        fc = part.function_call
                        tc_id = getattr(fc, "id", None) or f"call_{fc.name}"
                        tool_calls.append({
                            "id": tc_id,
                            "type": "function",
                            "function": {
                                "name": fc.name,
                                "arguments": json.dumps(dict(fc.args)) if fc.args else "{}"
                            }
                        })
                
                msg = {"role": openai_role}
                if text_parts:
                    msg["content"] = "\n".join(text_parts)
                else:
                    msg["content"] = ""
                
                if tool_calls:
                    msg["tool_calls"] = tool_calls
                
                self.messages.append(msg)

    def sync_openai_history(self, messages):
        """Uebernimmt portable History beim Wechsel zwischen OpenAI-Providern."""
        self._build_system_message()
        for message in messages or []:
            if message.get("role") == "system":
                continue
            self.messages.append(dict(message))



    def _get_tool_specs(self):
        base_tools = tools.get_openai_tools()
        if os.getenv("SONU_DELEGATED_JOB") == "1":
            return base_tools
        
        skill_tool = {"type": "function", "function": {
            "name": "activate_skill",
            "description": "Aktiviert ein Experten-Skill-Profil. name='off' deaktiviert. Verfuegbar: " + ", ".join(self.sonu_client.skills_mgr.list_skills()),
            "parameters": {"type": "object",
                "properties": {"name": {"type": "string", "description": "Skill-Name oder 'off'."}},
                "required": ["name"]}}}
                
        return base_tools + [skill_tool]

    def _set_skill(self, name):
        if name in (None, "", "none", "clear", "off", "aus", "deactivate"):
            self.sonu_client.skills_mgr.deactivate_skill()
            self._build_system_message()
            return True, "Skill deaktiviert. Zurueck zum Baseline-Modus."
        try:
            self.sonu_client.skills_mgr.activate_skill(name)
        except Exception:
            avail = ", ".join(self.sonu_client.skills_mgr.list_skills()) or "(keine)"
            return False, f"Skill '{name}' nicht gefunden. Verfuegbar: {avail}"
        self._build_system_message()
        return True, f"Skill '{name}' aktiviert."

    def _is_k3(self) -> bool:
        return "kimi-k3" in self.model.lower()

    def _k3_max_output_tokens(self) -> int:
        return max(1, int(os.getenv("SONU_K3_MAX_OUTPUT_TOKENS", "32768")))

    def _enforce_k3_budget(self, tool_specs, spent_this_turn: float):
        if not self._is_k3():
            return None, 0.0
        prompt_tokens = count_openai_message_tokens(self.messages, self.model, tool_specs)
        return self.sonu_client.storage_mgr.enforce_k3_budget(
            prompt_tokens,
            self._k3_max_output_tokens(),
            spent_this_turn=spent_this_turn,
        )

    def run_agent_turn(self, user_input, ui, max_steps=25):
        import time
        import openai
        self.messages.append({"role": "user", "content": user_input})
        seen_tool_results = {}
        empty_retries = 0
        spent_this_turn = 0.0
        
        # Check and compress before starting the loop
        self.messages = compress_openai_messages(self.messages, self.model, self)
        try:
            from smart_router import SmartRouter
            use_tools = SmartRouter().needs_tools(user_input)
        except Exception:
            use_tools = True

        
        for _ in range(max_steps):
            reservation_id = None
            projected_cost = 0.0
            try:
                # Tool Specs vorbereiten
                tool_specs = self._get_tool_specs()
                kwargs = {
                    "model": self.model,
                    "messages": self.messages,
                }
                if use_tools:
                    kwargs["tools"] = tool_specs
                    kwargs["tool_choice"] = "auto"
                if self._is_k3():
                    kwargs["max_tokens"] = self._k3_max_output_tokens()
                    reservation_id, projected_cost = self._enforce_k3_budget(
                        tool_specs if use_tools else None, spent_this_turn
                    )
                
                try:
                    start_time = time.time()
                    with ui.show_spinner(f"Warte auf {self.provider_name} ({self.model})..."):
                        resp = self.client.chat.completions.create(**kwargs)
                    latency = (time.time() - start_time) * 1000
                except openai.BadRequestError as e:
                    err_msg = str(e).lower()
                    if "tool call validation failed" in err_msg or "tool_use_failed" in err_msg:
                        self.sonu_client.storage_mgr.release_k3_budget(reservation_id)
                        reservation_id = None
                        ui.show_agent_thought("(Tool-Call Format fehlerhaft, fordere Modell zur Korrektur auf...)")
                        self.messages.append({
                            "role": "user", 
                            "content": f"System Error: Your last tool call failed validation with: {e}\n\nPlease correct your tool call format. Do NOT append arguments to the tool name. Output valid JSON arguments."
                        })
                        continue
                    elif "tool" in err_msg or "function" in err_msg:
                        ui.show_agent_thought(f"({self.provider_name} scheint Tool-Calling nicht zu unterstützen, Fallback auf reinen Chat...)")
                        kwargs.pop("tools", None)
                        kwargs.pop("tool_choice", None)
                        start_time = time.time()
                        with ui.show_spinner(f"Warte auf {self.provider_name} ({self.model})..."):
                            resp = self.client.chat.completions.create(**kwargs)
                        latency = (time.time() - start_time) * 1000
                    else:
                        raise e

            except openai.RateLimitError:
                self.sonu_client.storage_mgr.release_k3_budget(reservation_id)
                raise  # propagate directly — sonu_client._is_rate_limit_error() handles rotation
            except Exception:
                self.sonu_client.storage_mgr.release_k3_budget(reservation_id)
                raise
            
            prompt_tokens = 0
            completion_tokens = 0
            if hasattr(resp, "usage") and resp.usage:
                prompt_tokens = getattr(resp.usage, "prompt_tokens", 0)
                completion_tokens = getattr(resp.usage, "completion_tokens", 0)
            
            actual_cost = None
            if prompt_tokens or completion_tokens:
                if hasattr(self, "sonu_client") and hasattr(self.sonu_client, "storage_mgr"):
                    estimated_cost = self.sonu_client.storage_mgr.estimate_cost(
                        self.model, prompt_tokens, completion_tokens
                    )
                    self.sonu_client.storage_mgr.log_token_usage(
                        provider=self.provider_name,
                        model=self.model,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        latency_ms=latency,
                        estimated_cost_usd=estimated_cost
                    )
                    spent_this_turn += estimated_cost
                    actual_cost = estimated_cost
            if reservation_id:
                self.sonu_client.storage_mgr.settle_k3_budget(reservation_id, actual_cost)
                if actual_cost is None:
                    spent_this_turn += projected_cost
                
            msg = resp.choices[0].message
            
            if not msg.tool_calls:
                content = (msg.content or "").strip()
                if content:
                    assistant_message = _serialize_assistant_message(msg)
                    self.messages.append(assistant_message)
                    return content
                if empty_retries < 2:
                    empty_retries += 1
                    empty_message = _serialize_assistant_message(msg)
                    self.messages.append(empty_message)
                    self.messages.append({
                        "role": "user",
                        "content": (
                            "Your previous response contained no final text. "
                            "Complete the requested task now and return a non-empty final answer."
                        ),
                    })
                    continue
                return "(Provider lieferte wiederholt eine leere Antwort.)"
                
            interim = (msg.content or "").strip()
            if interim:
                ui.show_agent_thought(interim)
                
            # Preserve the complete provider message for the next turn.
            assistant_msg = _serialize_assistant_message(msg)
            self.messages.append(assistant_msg)
            
            for tc in msg.tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                except Exception:
                    args = {}
                    
                ui.show_tool_call(name, args)
                signature = (name, json.dumps(args, sort_keys=True, default=str))
                
                if signature in seen_tool_results:
                    result = seen_tool_results[signature]
                    ui.show_tool_result(name, "duplicate call skipped; cached result reused")
                elif name == "activate_skill" and os.getenv("SONU_DELEGATED_JOB") != "1":
                    ok, m = self._set_skill(args.get("name"))
                    ui.show_tool_result(name, m, rejected=not ok)
                    result = m
                else:
                    decision = tools.permission_decision(
                        name, args, yolo=getattr(ui, "yolo", False)
                    )

                    if decision == "deny":
                        result = "ABGELEHNT: Sonu-Sicherheitsrichtlinie blockiert diese Aktion."
                        ui.show_tool_result(name, result, rejected=True)
                    elif decision == "ask" and not ui.confirm_action(name, args):
                        result = "ABGELEHNT: Der Nutzer hat diese Aktion abgelehnt."
                        ui.show_tool_result(name, result, rejected=True)
                    else:
                        result = tools.dispatch(name, args)
                        ui.show_tool_result(name, result)
                seen_tool_results[signature] = result
                        
                self.messages.append({
                    "role": "tool", "tool_call_id": tc.id, "content": str(result),
                })
                
        return "(Abbruch: maximale Anzahl an Tool-Schritten erreicht.)"
