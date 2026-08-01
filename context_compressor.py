import json
import re
import tiktoken
from google.genai import types
import jit_context

def transform_code_blocks_to_ast(text: str) -> str:
    """
    Sucht nach Python Code-Blöcken im Markdown-Format (```python ... ```)
    und ersetzt sie durch ihr kompaktes AST-Skelett zur massiven Token-Ersparnis.
    """
    if not text:
        return text
    
    def replacer(match):
        code = match.group(1).strip()
        ast_skeleton = jit_context.generate_skeleton_from_source(code)
        if ast_skeleton and not ast_skeleton.startswith("# Error"):
            return f"```python\n# [AST transformed code block to save tokens]\n{ast_skeleton}\n```"
        return match.group(0)
        
    pattern = re.compile(r"```python\n(.*?)\n```", re.DOTALL)
    return pattern.sub(replacer, text)


def apply_observation_masking_openai(messages: list, keep_last_turns: int = 3) -> list:
    """Ersetzt extrem lange Tool-Ausgaben in älteren Turns durch Platzhalter (Observation Masking)."""
    mask_limit = len(messages) - (keep_last_turns * 2)
    new_messages = []
    for i, msg in enumerate(messages):
        if i < mask_limit and msg.get("role") == "tool":
            content = msg.get("content", "")
            if isinstance(content, str) and len(content) > 300:
                msg = msg.copy()
                msg["content"] = f"[Output Masked: {len(content)} characters of tool output omitted to save tokens]"
        new_messages.append(msg)
    return new_messages


def apply_observation_masking_gemini(history: list, keep_last_turns: int = 3) -> list:
    """Ersetzt extrem lange Tool-Ausgaben in älteren Turns durch Platzhalter (Observation Masking) für Gemini."""
    mask_limit = len(history) - (keep_last_turns * 2)
    new_history = []
    for i, content in enumerate(history):
        if i < mask_limit:
            new_parts = []
            for part in (content.parts or []):
                # Falls part ein function_response-Objekt ist, und response-Dict Felder enthält
                if hasattr(part, "function_response") and part.function_response and part.function_response.response:
                    resp_dict = part.function_response.response
                    for key in list(resp_dict.keys()):
                        val = resp_dict[key]
                        if isinstance(val, str) and len(val) > 300:
                            resp_dict[key] = f"[Output Masked: {len(val)} characters of tool output omitted to save tokens]"
                new_parts.append(part)
            content.parts = new_parts
        new_history.append(content)
    return new_history


def prune_text_with_span_protect(text: str, target_ratio: float = 0.5) -> str:
    """Kürzt Text zeilenweise unter Schutz struktureller Elemente (JSON, Code-Strukturen, Header)."""
    if not text:
        return text
    lines = text.splitlines()
    prunable_indices = []

    for idx, line in enumerate(lines):
        trimmed = line.strip()
        is_protected = (
            trimmed.startswith(("#", "```", "[", "]", "{", "}")) or
            (":" in trimmed and ('"' in trimmed or "'" in trimmed)) or
            trimmed.startswith(("- **", "* **"))
        )
        if not is_protected:
            prunable_indices.append(idx)

    total_to_remove = int(len(lines) * (1 - target_ratio))
    to_remove = set(prunable_indices[:total_to_remove])

    result_lines = [lines[i] for i in range(len(lines)) if i not in to_remove]
    return "\n".join(result_lines)



def count_tokens(text: str, model_name: str = "gpt-3.5-turbo") -> int:
    """Schätzt die Tokenzahl eines Textes. Nutzt standardmäßig cl100k_base."""
    try:
        encoding = tiktoken.encoding_for_model(model_name)
    except KeyError:
        encoding = tiktoken.get_encoding("cl100k_base")
    return len(encoding.encode(text))


def count_openai_message_tokens(messages: list, model_name: str = "gpt-3.5-turbo", tools=None) -> int:
    """Count every serialized request field, including reasoning and tool arguments."""
    payload = {"messages": messages}
    if tools:
        payload["tools"] = tools
    return count_tokens(json.dumps(payload, ensure_ascii=False, default=str), model_name)

def get_model_limit(model_name: str) -> int:
    """Gibt das ungefähre Token-Limit für gängige Modelle zurück."""
    model_name = model_name.lower()
    if "kimi-k3" in model_name:
        return 1_048_576
    if "gemini-1.5" in model_name or "gemini-2" in model_name or "gemini-3" in model_name:
        return 1_000_000 # Eher defensiv
    elif "gpt-4o" in model_name or "gpt-4-turbo" in model_name:
        return 128_000
    elif "claude-3" in model_name:
        return 200_000
    elif "llama-3" in model_name:
        return 8_192 if "8b" in model_name else 128_000
    elif "grok" in model_name:
        return 128_000
    return 128_000 # Default fallback

def compress_openai_messages(messages: list, model_name: str, client_or_agent) -> list:
    """Komprimiert OpenAI-kompatible Nachrichten, falls Budget überschritten."""
    is_k3 = "kimi-k3" in model_name.lower()
    # K3 requires preserved tool/thinking history. Retained K3 turns must not
    # be altered by observation masking.
    if not is_k3:
        messages = apply_observation_masking_openai(messages)
    limit = get_model_limit(model_name)
    # K3 can accept 1M tokens, but compact at 300k by default to bound cost
    # while avoiding the previous accidental 30k ceiling.
    threshold = (
        min(int(limit * 0.85), 300_000)
        if is_k3
        else min(int(limit * 0.7), 30_000)
    )

    total_tokens = count_openai_message_tokens(messages, model_name)
        
    if total_tokens <= threshold:
        return messages

    # Suche nach der letzten System Message
    sys_end = 0
    for i, msg in enumerate(messages):
        if msg.get("role") == "system":
            sys_end = i + 1

    history_msgs = messages[sys_end:]
    if len(history_msgs) < 3:
        return messages # Zu kurz für Kompression
        
    # Wir wollen die ältesten 30% der history messages komprimieren
    to_compress_count = int(len(history_msgs) * 0.3)
    # Nicht mitten in einem tool_call / tool response abbrechen
    while to_compress_count < len(history_msgs) and history_msgs[to_compress_count].get("role") == "tool":
        to_compress_count += 1
        
    if to_compress_count == 0:
        return messages
        
    msgs_to_compress = history_msgs[:to_compress_count]
    remaining_msgs = history_msgs[to_compress_count:]
    
    summary = (
        summarize_messages_locally(msgs_to_compress)
        if is_k3
        else summarize_messages_openai(msgs_to_compress, client_or_agent)
    )
    
    compressed_msg = {
        "role": "user", 
        "content": f"[SYSTEM_MEMORY: ZUSAMMENFASSUNG ALTER CHATS]\n{summary}"
    }
    
    return messages[:sys_end] + [compressed_msg] + remaining_msgs


def summarize_messages_locally(messages: list, max_chars: int = 30_000) -> str:
    """Deterministic, zero-provider compaction for paid preserved-history models."""
    parts = []
    for message in messages:
        role = str(message.get("role", "unknown")).upper()
        content = str(message.get("content") or "")
        if len(content) > 4_000:
            content = content[:2_000] + "\n[... lokal gekuerzt ...]\n" + content[-2_000:]
        tool_names = []
        for call in message.get("tool_calls") or []:
            if isinstance(call, dict):
                name = (call.get("function") or {}).get("name")
                if name:
                    tool_names.append(name)
        suffix = f" [Tools: {', '.join(tool_names)}]" if tool_names else ""
        parts.append(f"{role}: {content}{suffix}")
    rendered = "\n".join(parts)
    if len(rendered) > max_chars:
        half = max_chars // 2
        rendered = rendered[:half] + "\n[... lokale Zusammenfassung gekuerzt ...]\n" + rendered[-half:]
    return rendered

def summarize_messages_openai(messages: list, agent) -> str:
    """Führt einen API Call aus, um Nachrichten zusammenzufassen."""
    text_to_summarize = []
    for m in messages:
        role = m.get("role", "unknown")
        content = m.get("content") or ""
        content = transform_code_blocks_to_ast(content)
        if role == "assistant" and m.get("tool_calls"):
            content += " [Tool Calls getätigt]"
        text_to_summarize.append(f"{role.upper()}: {content}")
        
    full_text = "\n".join(text_to_summarize)
    
    # Nutze den Client des Agenten für die Zusammenfassung
    prompt = f"Bitte fasse den folgenden Gesprächsverlauf kurz und prägnant zusammen, fokussiere dich auf Fakten und Code-Zustände, die für den weiteren Verlauf wichtig sind:\n\n{full_text}"
    try:
        resp = agent.client.chat.completions.create(
            model=agent.model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=500
        )
        return resp.choices[0].message.content or "Zusammenfassung fehlgeschlagen."
    except Exception as e:
        return f"Kontext komprimiert, aber Zusammenfassung schlug fehl: {e}"

# Free-Tier-Schonung: komprimiere aggressiv, damit nicht jeder Turn die
# Tagesquota (~1M Token/Tag pro Key) auffrisst. Hartes Limit statt 70% von 1M.
_FREE_TIER_HISTORY_BUDGET = 40_000

def compress_gemini_history(history: list, model_name: str, client) -> list:
    """Komprimiert Gemini Chat History, falls Token-Budget überschritten."""
    history = apply_observation_masking_gemini(history)
    threshold = _FREE_TIER_HISTORY_BUDGET

    total_tokens = 0
    for content in history:
        for part in content.parts:
            if part.text:
                 total_tokens += count_tokens(part.text)
            elif part.function_call:
                 total_tokens += 50
            elif part.function_response:
                 total_tokens += count_tokens(str(part.function_response))
                 
    if total_tokens <= threshold:
        return history
        
    if len(history) < 3:
        return history
         
    to_compress_count = int(len(history) * 0.3)
    if to_compress_count % 2 != 0:
        to_compress_count += 1 # Paarweise (user/model) lassen
        
    if to_compress_count == 0 or to_compress_count >= len(history):
        return history

    # Darauf achten, nicht nach einem function_call abzuschneiden, 
    # sodass die verbleibenden Nachrichten mit einer function_response beginnen
    while to_compress_count < len(history):
        next_msg = history[to_compress_count]
        has_function_response = any(p.function_response for p in next_msg.parts)
        if has_function_response:
            to_compress_count += 2
        else:
            break

    if to_compress_count >= len(history):
        return history
        
    msgs_to_compress = history[:to_compress_count]
    remaining_msgs = history[to_compress_count:]
    
    summary = summarize_messages_gemini(msgs_to_compress, client, model_name)
    
    # Gemini History erwartet ein Part und role ("user" oder "model")
    # Wir fügen die Zusammenfassung als User-Nachricht und ein "Ok" vom Model ein,
    # um das Alternieren von user/model beizubehalten, falls nötig.
    compressed_history = [
        types.Content(role="user", parts=[types.Part.from_text(text=f"[SYSTEM_MEMORY: ZUSAMMENFASSUNG ALTER CHATS]\n{summary}")]),
        types.Content(role="model", parts=[types.Part.from_text(text="Verstanden. Ich werde das im weiteren Verlauf berücksichtigen.")])
    ]
    
    return compressed_history + remaining_msgs

def summarize_messages_gemini(history: list, client, model_name: str) -> str:
    """Führt einen API Call aus, um Gemini Nachrichten zusammenzufassen."""
    text_to_summarize = []
    for content in history:
        role = content.role
        text_parts = []
        for p in content.parts:
            if p.text: text_parts.append(transform_code_blocks_to_ast(p.text))
            elif p.function_call: text_parts.append(f"[Tool Call: {p.function_call.name}]")
        text_to_summarize.append(f"{role.upper()}: {' '.join(text_parts)}")
        
    full_text = "\n".join(text_to_summarize)
    prompt = f"Bitte fasse den folgenden Gesprächsverlauf kurz und prägnant zusammen, fokussiere dich auf Fakten und Code-Zustände, die für den weiteren Verlauf wichtig sind:\n\n{full_text}"
    
    try:
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt
        )
        return resp.text or "Zusammenfassung fehlgeschlagen."
    except Exception as e:
         return f"Kontext komprimiert, aber Zusammenfassung schlug fehl: {e}"
