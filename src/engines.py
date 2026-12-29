"""Elección del motor de IA."""
ENGINES = ("gemini", "ollama")


def create_brain(engine: str = "gemini"):
    if engine == "ollama":
        from src.ollama_brain import OllamaBrain
        return OllamaBrain()
    if engine == "gemini":
        from src.brain import GeminiBrain
        return GeminiBrain()
    raise ValueError(f"motor desconocido: {engine}")
