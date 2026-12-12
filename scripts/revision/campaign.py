"""Lanza campañas con los cinco modelos del piloto."""
import experimental
from replacement import ADDITIONAL_CONFIGS

if __name__ == "__main__":
    experimental.CONFIGS = {
        **{key: experimental.CONFIGS[key] for key in ("qwen4b", "qwen9b")},
        **ADDITIONAL_CONFIGS,
    }
    experimental.main()
