#!/bin/bash
export DEEPSEEK_API_KEY=$(secret-tool lookup service LLMKey account deepseek-key)
graphify extract . --backend deepseek
