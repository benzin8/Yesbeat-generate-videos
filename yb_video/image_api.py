from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image

DEFAULT_API_URL = "https://projectsflow.ru/api/ai/image-jobs"


@dataclass(frozen=True)
class QuotaInfo:
    active: int
    remaining: int


def _split_tokens(raw: str | None) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    for part in raw.replace(",", " ").replace(";", " ").split():
        t = part.strip()
        if t and t not in out:
            out.append(t)
    return out


def discover_tokens(api_url: str = DEFAULT_API_URL, explicit_token: str | None = None) -> list[str]:
    tokens = _split_tokens(explicit_token)
    for env_key in ("PROJECTSFLOW_IMAGE_TOKEN", "PROJECTSFLOW_API_TOKEN"):
        for t in _split_tokens(os.environ.get(env_key)):
            if t not in tokens:
                tokens.append(t)

    parsed_target = urllib.parse.urlparse(api_url)
    target_origin = f"{parsed_target.scheme}://{parsed_target.netloc}".lower()

    candidates = [
        Path.cwd() / "projectsflow-image.local.json",
        Path(__file__).resolve().parent.parent / "projectsflow-image.local.json",
        Path(r"C:\Scripts\Config\projectsflow-image.local.json"),
        Path.home() / ".config" / "projectsflow" / "agent.json",
    ]
    for cfg_path in candidates:
        if not cfg_path.is_file():
            continue
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            cfg_url = str(data.get("apiUrl") or "")
            if cfg_url:
                p = urllib.parse.urlparse(cfg_url)
                if f"{p.scheme}://{p.netloc}".lower() != target_origin:
                    continue
            for item in data.get("tokens") or []:
                for t in _split_tokens(str(item)):
                    if t not in tokens:
                        tokens.append(t)
            for t in _split_tokens(str(data.get("token") or "")):
                if t not in tokens:
                    tokens.append(t)
        except Exception:
            continue
    return tokens


class ProjectsFlowImageClient:
    """Minimal, resilient client for https://projectsflow.ru/api/ai/image-jobs."""

    def __init__(self, api_url: str = DEFAULT_API_URL, token: str | None = None) -> None:
        self.api_url = (api_url or DEFAULT_API_URL).strip().rstrip("/")
        self.tokens = discover_tokens(self.api_url, token)
        if not self.tokens:
            raise RuntimeError(
                "Не найден токен ProjectsFlow. Укажите Bearer-токен в настройках, "
                "переменной PROJECTSFLOW_IMAGE_TOKEN или projectsflow-image.local.json."
            )

    def _request_json(
        self,
        url: str,
        token: str,
        method: str = "GET",
        body: bytes | None = None,
        content_type: str | None = None,
        timeout: float = 45.0,
    ) -> tuple[int, dict]:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "YesBeat-VideoGenerator/1.0",
        }
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = ""
            try:
                raw = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            try:
                parsed = json.loads(raw) if raw else {}
            except Exception:
                parsed = {"message": raw[:240]}
            return exc.code, parsed

    def get_quota(self) -> QuotaInfo:
        total_remaining = 0
        min_active = 999
        last_err = "Не удалось проверить квоту"
        ok = False
        for tok in self.tokens:
            code, data = self._request_json(f"{self.api_url}/quota", tok, timeout=15.0)
            if 200 <= code < 300 and "remaining" in data:
                ok = True
                total_remaining += int(data.get("remaining", 0))
                min_active = min(min_active, int(data.get("active", 0)))
            else:
                last_err = f"HTTP {code}: {data.get('message') or data.get('error') or ''}"
        if not ok:
            raise RuntimeError(f"ProjectsFlow quota error: {last_err}")
        return QuotaInfo(active=0 if min_active == 999 else min_active, remaining=total_remaining)

    def generate_image(
        self,
        prompt: str,
        out_path: Path,
        width: int = 1536,
        height: int = 1024,
        references: list[Path] | None = None,
        on_progress: Callable[[str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> Path:
        clean_prompt = prompt.strip()
        if not clean_prompt or len(clean_prompt) > 8000:
            raise ValueError("Промпт должен содержать от 1 до 8000 символов.")

        boundary = f"----ybvid{uuid.uuid4().hex}"
        chunks: list[bytes] = []
        for k, v in (("prompt", clean_prompt), ("width", str(width)), ("height", str(height))):
            chunks.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8")
            )

        for idx, ref_path in enumerate((references or [])[:8], start=1):
            with Image.open(ref_path) as im:
                im_rgb = im.convert("RGB")
                im_rgb.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im_rgb.save(buf, format="PNG", optimize=True)
                png_bytes = buf.getvalue()
            chunks.append(
                (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="images"; '
                    f'filename="reference-{idx}.png"\r\nContent-Type: image/png\r\n\r\n'
                ).encode("utf-8")
                + png_bytes
                + b"\r\n"
            )
        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        multipart_body = b"".join(chunks)
        ctype = f"multipart/form-data; boundary={boundary}"

        # Pick token with available slot and submit job (no blind retry on timeout to avoid duplicate jobs)
        chosen_token = self.tokens[0]
        job_id = ""
        submit_deadline = time.monotonic() + 300.0
        while time.monotonic() < submit_deadline:
            if is_cancelled and is_cancelled():
                raise InterruptedError("Отменено пользователем.")
            submitted = False
            last_msg = ""
            for tok in self.tokens:
                code, qdata = self._request_json(f"{self.api_url}/quota", tok, timeout=15.0)
                if 200 <= code < 300:
                    if int(qdata.get("remaining", 0)) <= 0:
                        last_msg = "Суточный лимит генераций исчерпан."
                        continue
                    if int(qdata.get("active", 0)) >= 2:
                        last_msg = "Все слоты генерации заняты (2/2), ждём освобождения..."
                        continue
                code, jdata = self._request_json(
                    self.api_url, tok, method="POST", body=multipart_body, content_type=ctype, timeout=60.0
                )
                if code == 429:
                    last_msg = "Слот занят (HTTP 429), ждём..."
                    continue
                if not (200 <= code < 300):
                    raise RuntimeError(
                        f"ProjectsFlow отклонил запрос (HTTP {code}): {jdata.get('message') or jdata.get('error')}"
                    )
                job_id = str(jdata.get("id") or "").strip()
                if not job_id:
                    raise RuntimeError("ProjectsFlow не вернул ID задачи.")
                chosen_token = tok
                submitted = True
                break
            if submitted:
                break
            if on_progress:
                on_progress(last_msg or "Ожидание свободного слота ProjectsFlow...")
            time.sleep(6.0)

        if not job_id:
            raise RuntimeError("Не удалось поставить генерацию в очередь ProjectsFlow.")

        if on_progress:
            on_progress(f"Генерация ИИ-сцены запущена ({job_id[:8]}…)...")

        t0 = time.monotonic()
        poll_deadline = t0 + 900.0
        consecutive_errors = 0
        while time.monotonic() < poll_deadline:
            if is_cancelled and is_cancelled():
                raise InterruptedError("Отменено пользователем.")
            time.sleep(3.5)
            try:
                code, state = self._request_json(f"{self.api_url}/{job_id}", chosen_token, timeout=25.0)
            except Exception:
                consecutive_errors += 1
                if consecutive_errors > 5:
                    raise
                continue

            if code in (408, 429) or code >= 500:
                consecutive_errors += 1
                if consecutive_errors > 5:
                    raise RuntimeError(f"Сбой опроса ProjectsFlow (HTTP {code}).")
                continue
            consecutive_errors = 0

            status = str(state.get("status") or "").lower()
            elapsed = int(time.monotonic() - t0)
            if status in ("succeeded", "completed"):
                break
            if status in ("failed", "error", "cancelled"):
                err_txt = state.get("error") or state.get("message") or status
                raise RuntimeError(f"Ошибка генерации ProjectsFlow: {err_txt}")
            if status == "queued" and elapsed > 180:
                raise RuntimeError(
                    "Воркер очереди ProjectsFlow (Ralph) сейчас не активен — задача ждёт в очереди >3 мин."
                )
            if on_progress:
                stage = "В очереди" if status == "queued" else "ИИ рисует оформление"
                on_progress(f"{stage}… {elapsed} сек")
        else:
            raise TimeoutError(f"Превышено время ожидания генерации ({job_id}).")

        if on_progress:
            on_progress("Скачивание готового PNG из ProjectsFlow…")

        img_req = urllib.request.Request(
            f"{self.api_url}/{job_id}/image",
            headers={
                "Authorization": f"Bearer {chosen_token}",
                "User-Agent": "YesBeat-VideoGenerator/1.0",
            },
        )
        with urllib.request.urlopen(img_req, timeout=60.0) as resp:
            png_data = resp.read()

        if not png_data:
            raise RuntimeError("ProjectsFlow вернул пустой файл изображения.")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(png_data)) as im:
            im.save(out_path, format="PNG")
        return out_path
