# AI Agents & Frameworks Research

This document summarizes the top GitHub repositories found relating to "AI agents" and "agent framework", as requested.

## Top GitHub Repositories

| Repository | URL | Stars | Description |
| :--- | :--- | :--- | :--- |
| **superpowers** | [https://github.com/obra/superpowers](https://github.com/obra/superpowers) | 238,387 | An agentic skills framework & software development methodology that works. |
| **ECC** | [https://github.com/affaan-m/ECC](https://github.com/affaan-m/ECC) | 221,503 | The agent harness performance optimization system. Skills, instincts, memory, security, and research-first development for Claude Code, Codex, Opencode, Cursor and beyond. |
| **hermes-agent** | [https://github.com/NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | 202,745 | The agent that grows with you. |
| **claw-code** | [https://github.com/ultraworkers/claw-code](https://github.com/ultraworkers/claw-code) | 194,282 | An agent-managed museum exhibit, built in Rust with Gajae-Code / LazyCodex — developed and maintained with no human intervention. |
| **opencode** | [https://github.com/anomalyco/opencode](https://github.com/anomalyco/opencode) | 178,440 | The open source coding agent. |
| **skills** | [https://github.com/anthropics/skills](https://github.com/anthropics/skills) | 155,064 | Public repository for Agent Skills. |
| **langflow** | [https://github.com/langflow-ai/langflow](https://github.com/langflow-ai/langflow) | 150,072 | Langflow is a powerful tool for building and deploying AI-powered agents and workflows. |
| **dify** | [https://github.com/langgenius/dify](https://github.com/langgenius/dify) | 146,543 | Production-ready platform for agentic workflow development. |
| **langchain** | [https://github.com/langchain-ai/langchain](https://github.com/langchain-ai/langchain) | 140,173 | The agent engineering platform. |
| **claude-code** | [https://github.com/anthropics/claude-code](https://github.com/anthropics/claude-code) | 134,338 | Claude Code is an agentic coding tool that lives in your terminal, understands your codebase, and helps you code faster by executing routine tasks, explaining complex code, and handling git workflows. |
| **agency-agents** | [https://github.com/msitarzewski/agency-agents](https://github.com/msitarzewski/agency-agents) | 115,739 | A complete AI agency at your fingertips - From frontend wizards to Reddit community ninjas, from whimsy injectors to reality checkers. Each agent is a specialized expert with personality, processes, and proven deliverables. |
| **awesome-llm-apps** | [https://github.com/Shubhamsaboo/awesome-llm-apps](https://github.com/Shubhamsaboo/awesome-llm-apps) | 115,554 | 100+ AI Agent & RAG apps you can actually run — clone, customize, ship. |
| **cc-switch** | [https://github.com/farion1231/cc-switch](https://github.com/farion1231/cc-switch) | 108,330 | A cross-platform desktop All-in-One assistant for Claude Code, Codex, OpenCode, OpenClaw, Gemini CLI & Hermes Agent. |

## Potential Integration for Sonu CLI

Based on the research above and the current goals of the `sonu-cli` architecture (as a robust, parallel-agent, multimodal CLI built primarily in Python), the following frameworks could be useful:

1. **Langchain & Langflow / Dify:**
   * **Use case:** Building complex agentic workflows, RAG (Retrieval-Augmented Generation), and tool integration.
   * **Benefit for Sonu:** The `sonu-cli` currently implements its own routing, context compression, and tool calling natively (e.g., `multi_provider_client.py`, `tools.py`). Incorporating concepts or adapting integrations from Langchain could standardise the tool registry or improve multi-step reasoning loops. Langflow/Dify could inspire a visual way to manage or orchestrate the existing background tasks and SwarmConsensus interactions.

2. **Claude Code / Opencode / ECC:**
   * **Use case:** Terminal-native autonomous coding.
   * **Benefit for Sonu:** Since `sonu-cli` operates directly in the terminal with features like YOLO-Mode and hot-reloading, reviewing the system architecture of `claude-code` or `ECC` could yield performance optimizations for the `Agent-Architect`/`Agent-Critic` loops and improve context awareness regarding the local filesystem without exceeding token quotas.

3. **Superpowers / Skills (Anthropic):**
   * **Use case:** Standardized skills repository.
   * **Benefit for Sonu:** `sonu-cli` already has a `skills/` directory for expert personas and the `EvolutionModule` for skill synthesis. Taking inspiration from the `superpowers` framework could formalize how these skills are loaded, validated, and chained together, making the `EvolutionModule` more reliable.

4. **Agency-Agents:**
   * **Use case:** Mixture of Experts (MoE) implementation.
   * **Benefit for Sonu:** `sonu-cli` utilizes a Mixture of Experts architecture via `expert_agents.py`. Reviewing how `agency-agents` defines specialized experts with distinct "processes and deliverables" could improve the prompt engineering and isolation of the sub-agents in `sonu-cli`'s Swarm Consensus.
