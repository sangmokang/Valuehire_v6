#!/bin/sh
set -eu
export OLLAMA_HOST=127.0.0.1:11435
export OLLAMA_MODELS="${VC_TALENT_MODEL_STORE:-$HOME/.local/share/vc-talent-engine/ollama-models}"
export OLLAMA_NO_CLOUD=1
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=2
export OLLAMA_KEEP_ALIVE=30m
exec ollama serve
