"""AI-powered prompt-based video clipping using LLM analysis of transcripts."""
import json
import logging
import os
from typing import List, Tuple, Optional, Dict, Any
from dataclasses import dataclass

import requests


@dataclass
class ClipSegment:
    """Represents a selected clip segment with metadata."""
    start: float
    end: float
    text: str
    score: float
    reason: str
    keywords: List[str]


class AIClipper:
    """Uses LLM to find relevant video segments based on user prompt."""
    
    def __init__(self, provider: str = "ollama", api_key: Optional[str] = None, model: Optional[str] = None):
        self.provider = provider.lower()
        self.api_key = api_key
        self.model = model or self._default_model()
        self.base_url = self._default_base_url()
    
    def _default_model(self) -> str:
        defaults = {
            "ollama": "llama3.1:8b",
            "openai": "gpt-4o-mini",
            "gemini": "gemini-1.5-flash",
        }
        return defaults.get(self.provider, "llama3.1:8b")
    
    def _default_base_url(self) -> str:
        urls = {
            "ollama": "http://127.0.0.1:11434",
            "openai": "https://api.openai.com/v1",
            "gemini": "https://generativelanguage.googleapis.com/v1beta",
        }
        return urls.get(self.provider, "http://127.0.0.1:11434")
    
    def find_clips(self, words: List[Tuple[float, float, str]], prompt: str, 
                   max_clips: int = 5, min_duration: float = 15, 
                   max_duration: float = 60, language: str = "ru") -> List[ClipSegment]:
        """
        Analyze transcript and find segments matching the prompt.
        
        Args:
            words: List of (start, end, word) from Whisper
            prompt: User's natural language request
            max_clips: Maximum number of clips to return
            min_duration: Minimum clip duration in seconds
            max_duration: Maximum clip duration in seconds
            language: "ru" or "en"
        
        Returns:
            List of ClipSegment objects
        """
        # Build full transcript with timestamps
        transcript = self._build_transcript(words)
        
        # Create analysis prompt
        analysis_prompt = self._create_prompt(transcript, prompt, max_clips, 
                                              min_duration, max_duration, language)
        
        # Call LLM
        try:
            response = self._call_llm(analysis_prompt)
            segments = self._parse_response(response, words)
            return segments[:max_clips]
        except Exception as e:
            logging.warning(f"AI clipping failed: {e}, falling back to heuristic")
            return self._fallback_selection(words, prompt, max_clips, min_duration, max_duration)
    
    def _build_transcript(self, words: List[Tuple[float, float, str]]) -> str:
        """Build formatted transcript with timestamps."""
        lines = []
        current_speaker = None
        current_start = None
        current_text = []
        
        for start, end, word in words:
            if current_start is None:
                current_start = start
            current_text.append(word)
            
            # Group by ~10 second chunks for readability
            if end - current_start >= 10:
                lines.append(f"[{current_start:.1f}s - {end:.1f}s] {' '.join(current_text)}")
                current_start = None
                current_text = []
        
        if current_text:
            lines.append(f"[{current_start:.1f}s - {words[-1][1]:.1f}s] {' '.join(current_text)}")
        
        return "\n".join(lines)
    
    def _create_prompt(self, transcript: str, user_prompt: str, max_clips: int,
                       min_dur: float, max_dur: float, language: str) -> str:
        """Create the prompt for LLM analysis."""
        
        lang_instruction = "Ответь на русском языке." if language == "ru" else "Answer in English."
        
        return f"""Ты — эксперт по монтажу видео для соцсетей (Reels/Shorts/TikTok). 
Проанализируй расшифровку видео и найди {max_clips} лучших фрагментов под запрос пользователя.

ЗАПРОС ПОЛЬЗОВАТЕЛЯ: "{user_prompt}"

РАСШИФРОВКА (с таймкодами):
{transcript}

ТРЕБОВАНИЯ:
- Длительность каждого клипа: {min_dur}–{max_dur} секунд
- Клипы не должны перекрываться
- Выбирай ТОЛЬКО фрагменты, ПОЛНОСТЬЮ соответствующие запросу
- Если подходящих моментов нет — верни пустой список
- Учитывай контекст, тон, эмоции, не просто ключевые слова

{lang_instruction}

ВЕРНИ ТОЛЬКО JSON в формате:
{{
  "clips": [
    {{
      "start": 12.5,
      "end": 45.2,
      "text": "Краткий текст фрагмента",
      "score": 95,
      "reason": "Почему этот момент подходит под запрос",
      "keywords": ["ключевые", "слова"]
    }}
  ]
}}"""
    
    def _call_llm(self, prompt: str) -> str:
        """Call the configured LLM provider."""
        if self.provider == "ollama":
            return self._call_ollama(prompt)
        elif self.provider == "openai":
            return self._call_openai(prompt)
        elif self.provider == "gemini":
            return self._call_gemini(prompt)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")
    
    def _call_ollama(self, prompt: str) -> str:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.3, "num_ctx": 8192}
        }
        r = requests.post(url, json=payload, timeout=(10, 120))
        r.raise_for_status()
        return r.json().get("response", "{}")
    
    def _call_openai(self, prompt: str) -> str:
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "response_format": {"type": "json_object"},
        }
        r = requests.post(url, json=payload, headers=headers, timeout=(10, 120))
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    
    def _call_gemini(self, prompt: str) -> str:
        url = f"{self.base_url}/models/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"},
        }
        r = requests.post(url, json=payload, timeout=(10, 120))
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    
    def _parse_response(self, response: str, words: List[Tuple[float, float, str]]) -> List[ClipSegment]:
        """Parse LLM JSON response into ClipSegments."""
        try:
            data = json.loads(response)
            clips = data.get("clips", [])
            segments = []
            
            for clip in clips:
                start = float(clip.get("start", 0))
                end = float(clip.get("end", 0))
                if end <= start:
                    continue
                
                # Find corresponding text from words
                clip_text = " ".join(w[2] for w in words if w[0] >= start and w[1] <= end)
                
                segments.append(ClipSegment(
                    start=start,
                    end=end,
                    text=clip_text or clip.get("text", ""),
                    score=float(clip.get("score", 50)),
                    reason=clip.get("reason", ""),
                    keywords=clip.get("keywords", [])
                ))
            
            # Sort by score descending
            segments.sort(key=lambda x: x.score, reverse=True)
            return segments
            
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logging.warning(f"Failed to parse AI response: {e}")
            return []
    
    def _fallback_selection(self, words: List[Tuple[float, float, str]], prompt: str,
                            max_clips: int, min_dur: float, max_dur: float) -> List[ClipSegment]:
        """Simple keyword-based fallback when AI is unavailable."""
        prompt_lower = prompt.lower()
        keywords = [w for w in prompt_lower.split() if len(w) > 3]
        
        # Score segments by keyword matches
        segments = []
        for i in range(0, len(words), 20):
            chunk = words[i:i+50]
            if not chunk:
                break
            start = chunk[0][0]
            end = chunk[-1][1]
            if end - start < min_dur or end - start > max_dur:
                continue
            
            text = " ".join(w[2] for w in chunk).lower()
            score = sum(1 for kw in keywords if kw in text) * 10
            
            if score > 0:
                segments.append(ClipSegment(
                    start=start, end=min(end, start + max_dur),
                    text=text[:200], score=min(score, 80),
                    reason=f"Найдены ключевые слова: {', '.join(kw for kw in keywords if kw in text)}",
                    keywords=[kw for kw in keywords if kw in text]
                ))
        
        segments.sort(key=lambda x: x.score, reverse=True)
        return segments[:max_clips]


def create_clipper_from_config(secrets: dict) -> AIClipper:
    """Create AIClipper from Streamlit secrets."""
    provider = secrets.get("AI_PROVIDER", "ollama").lower()
    api_key = secrets.get("AI_API_KEY")
    model = secrets.get("AI_MODEL")
    return AIClipper(provider=provider, api_key=api_key, model=model)