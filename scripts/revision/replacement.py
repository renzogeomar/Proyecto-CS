"""Ejecuta los tres modelos adicionales del piloto."""
import experimental

ADDITIONAL_CONFIGS = {
    "gemma3-4b": ("gemma3:4b-it-q4_K_M", 4096, 1536, ""),
    "llama31-8b": ("llama3.1:8b-instruct-q4_K_M", 4096, 1536, ""),
    "ministral3-3b": ("ministral-3:3b-instruct-2512-q4_K_M", 4096, 1536, ""),
}

if __name__ == "__main__":
    experimental.CONFIGS = ADDITIONAL_CONFIGS
    experimental.main()
