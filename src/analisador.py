"""
Módulo de análise de concursos por IA.
Analisa o texto da notícia do concurso — o PCI serve o PDF do edital por
JavaScript e o robots.txt do site bloqueia o acesso direto a ele.
Recebe preferências e credenciais via Config.
"""
from abc import ABC, abstractmethod
from config import AnaliseIAConfig


class Analyzer(ABC):
    def analisar(self, texto: str) -> str:
        if not texto.strip():
            return "Texto da notícia indisponível."
        try:
            return self._perguntar(texto)
        except Exception as e:
            return f"⚠️ Erro ao analisar: {type(e).__name__}: {e}"

    @abstractmethod
    def _perguntar(self, texto: str) -> str:
        pass

    def fechar(self) -> None:
        """Libera recursos (memória, conexões). Default: no-op."""
        pass


class GeminiAnalyzer(Analyzer):
    def __init__(self, api_key: str, modelo: str, prompt: str):
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self.modelo = modelo
        self.prompt = prompt

    def _perguntar(self, texto):
        response = self.client.models.generate_content(
            model=self.modelo,
            contents=[f"{self.prompt}\n\n--- NOTÍCIA ---\n{texto}"],
        )
        return response.text


class OllamaAnalyzer(Analyzer):
    def __init__(self, modelo: str, prompt: str, host: str | None, max_chars: int):
        from ollama import Client
        self.client = Client(host=host) if host else Client()
        self.modelo = modelo
        self.prompt = prompt
        self.max_chars = max_chars
        self.num_ctx = (max_chars // 3) + 1024

    def _perguntar(self, texto):
        if len(texto) > self.max_chars:
            texto = texto[:self.max_chars] + "\n\n[... truncado ...]"
        response = self.client.generate(
            model=self.modelo,
            prompt=f"{self.prompt}\n\n--- NOTÍCIA ---\n{texto}",
            options={"num_ctx": self.num_ctx},
        )
        return response["response"]

    def fechar(self):
        """Descarrega o modelo da memória do Ollama (keep_alive=0)."""
        try:
            self.client.generate(model=self.modelo, prompt="", keep_alive=0)
        except Exception as e:
            print(f"⚠️ Falha ao descarregar modelo: {e}")


def criar_analisador(cfg: AnaliseIAConfig) -> Analyzer:
    if cfg.tipo == "gemini":
        return GeminiAnalyzer(cfg.gemini_api_key, cfg.modelo, cfg.prompt)

    if cfg.tipo == "ollama":
        return OllamaAnalyzer(cfg.modelo, cfg.prompt, cfg.host, cfg.max_chars)

    raise ValueError(f"analise_ia.tipo '{cfg.tipo}' não suportado")
