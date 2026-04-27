from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
import yaml
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from openai import OpenAI
from pypdf import PdfReader
from docx import Document
from playwright.sync_api import sync_playwright


@dataclass
class ApplicantProfile:
    full_name: str
    email: str
    phone: str
    linkedin: str
    location: str


class DocumentLoader:
    @staticmethod
    def read_text(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            return DocumentLoader._read_pdf(path)
        if suffix in {".docx", ".doc"}:
            return DocumentLoader._read_docx(path)
        if suffix in {".txt", ".md"}:
            return path.read_text(encoding="utf-8", errors="ignore")
        return ""

    @staticmethod
    def _read_pdf(path: Path) -> str:
        reader = PdfReader(str(path))
        chunks: list[str] = []
        for page in reader.pages:
            chunks.append(page.extract_text() or "")
        return "\n".join(chunks)

    @staticmethod
    def _read_docx(path: Path) -> str:
        doc = Document(str(path))
        return "\n".join(paragraph.text for paragraph in doc.paragraphs)


class LLMAnalyzer:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def extract_job_keywords(self, applicant_material: str) -> list[str]:
        prompt = (
            "你是职业规划助手。根据候选人的简历与证书内容，"
            "返回最适合投递岗位的关键词列表（20个以内），JSON格式："
            "{\"keywords\": [\"...\"]}，不要输出其他内容。"
        )
        completion = self.client.chat.completions.create(
            model=self.model,
            temperature=0.2,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": applicant_material[:25000]},
            ],
        )
        raw = completion.choices[0].message.content or "{}"
        data = json.loads(raw)
        keywords = data.get("keywords", [])
        return [k.strip() for k in keywords if isinstance(k, str) and k.strip()]

    def generate_cover_letter(
        self,
        applicant_material: str,
        job_title: str,
        company: str,
        language: str = "en",
    ) -> str:
        lang_hint = "German (Anschreiben style)" if language.lower().startswith("de") else "English"
        prompt = (
            f"Write a concise {lang_hint} cover letter tailored for job application. "
            "Use formal tone, avoid fabrication, reference only provided profile."
        )
        completion = self.client.chat.completions.create(
            model=self.model,
            temperature=0.5,
            messages=[
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": (
                        f"Job title: {job_title}\nCompany: {company}\n"
                        f"Candidate profile:\n{applicant_material[:18000]}"
                    ),
                },
            ],
        )
        return completion.choices[0].message.content or ""


class JobSearcher:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            }
        )

    def search_duckduckgo(self, keywords: list[str], max_jobs: int = 10) -> list[dict[str, str]]:
        query = " ".join(keywords[:6]) + " jobs"
        resp = self.session.get("https://duckduckgo.com/html/", params={"q": query}, timeout=30)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        results: list[dict[str, str]] = []
        for card in soup.select(".result"):
            a = card.select_one(".result__a")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            link = a.get("href", "")
            snippet = (card.select_one(".result__snippet") or card).get_text(" ", strip=True)
            if not re.search(r"job|career|apply|职位|招聘", f"{title} {snippet}", re.I):
                continue
            results.append({"title": title, "url": link, "snippet": snippet})
            if len(results) >= max_jobs:
                break
        return results


class AutoApplyBot:
    def __init__(self, profile: ApplicantProfile, resume_path: Path, cert_paths: list[Path]) -> None:
        self.profile = profile
        self.resume_path = resume_path
        self.cert_paths = cert_paths

    def apply_to_targets(self, targets: list[dict[str, Any]], cover_letter: str, dry_run: bool = True) -> None:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()

            for target in targets:
                page.goto(target["url"], wait_until="domcontentloaded")
                fields = target.get("fields", {})
                uploads = target.get("uploads", {})

                self._fill_if(page, fields.get("full_name"), self.profile.full_name)
                self._fill_if(page, fields.get("email"), self.profile.email)
                self._fill_if(page, fields.get("phone"), self.profile.phone)
                self._fill_if(page, fields.get("location"), self.profile.location)
                self._fill_if(page, fields.get("cover_letter"), cover_letter)

                self._upload_if(page, uploads.get("resume"), self.resume_path)
                if self.cert_paths:
                    self._upload_if(page, uploads.get("certificates"), self.cert_paths[0])

                if not dry_run and target.get("submit"):
                    page.click(target["submit"])

            browser.close()

    @staticmethod
    def _fill_if(page, selector: str | None, value: str) -> None:
        if selector and value:
            locator = page.locator(selector).first
            if locator.count() > 0:
                locator.fill(value)

    @staticmethod
    def _upload_if(page, selector: str | None, file_path: Path) -> None:
        if selector and file_path.exists():
            locator = page.locator(selector).first
            if locator.count() > 0:
                locator.set_input_files(str(file_path.resolve()))


def load_profile_from_env() -> ApplicantProfile:
    return ApplicantProfile(
        full_name=os.getenv("APPLICANT_NAME", ""),
        email=os.getenv("APPLICANT_EMAIL", ""),
        phone=os.getenv("APPLICANT_PHONE", ""),
        linkedin=os.getenv("APPLICANT_LINKEDIN", ""),
        location=os.getenv("APPLICANT_LOCATION", ""),
    )


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Automated job matching + assisted application bot")
    parser.add_argument("--resume", required=True, type=Path, help="Path to CV/resume")
    parser.add_argument("--cert", nargs="*", type=Path, default=[], help="Certificates or internship proofs")
    parser.add_argument("--targets", type=Path, default=Path("config/application_targets.example.yaml"))
    parser.add_argument("--language", default="en", help="Cover letter language: en/de")
    parser.add_argument("--dry-run", action="store_true", help="Fill forms without submitting")
    args = parser.parse_args()

    api_key = os.getenv("LLM_API_KEY", "")
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    max_jobs = int(os.getenv("MAX_JOBS", "10"))

    if not api_key:
        raise RuntimeError("请先在 .env 中设置 LLM_API_KEY")

    profile = load_profile_from_env()

    material_parts = [DocumentLoader.read_text(args.resume)]
    for cert_path in args.cert:
        material_parts.append(DocumentLoader.read_text(cert_path))
    applicant_material = "\n\n".join(p for p in material_parts if p.strip())

    analyzer = LLMAnalyzer(api_key=api_key, base_url=base_url, model=model)
    keywords = analyzer.extract_job_keywords(applicant_material)

    searcher = JobSearcher()
    jobs = searcher.search_duckduckgo(keywords, max_jobs=max_jobs)

    print("\n=== 推荐投递关键词 ===")
    print("; ".join(keywords))

    print("\n=== 自动搜索岗位结果 ===")
    for idx, job in enumerate(jobs, 1):
        print(f"{idx}. {job['title']}\n   {job['url']}\n   {job['snippet']}\n")

    company = "Target Company"
    title = jobs[0]["title"] if jobs else "Target Role"
    cover_letter = analyzer.generate_cover_letter(applicant_material, title, company, args.language)
    print("\n=== 自动生成 Cover Letter / Anschreiben ===\n")
    print(cover_letter)

    target_cfg = yaml.safe_load(args.targets.read_text(encoding="utf-8")) if args.targets.exists() else {}
    targets = target_cfg.get("targets", [])
    if targets:
        bot = AutoApplyBot(profile, resume_path=args.resume, cert_paths=args.cert)
        bot.apply_to_targets(targets=targets, cover_letter=cover_letter, dry_run=args.dry_run)
        print(f"\n已处理 {len(targets)} 个申请页面。dry_run={args.dry_run}")
    else:
        print("\n未发现可自动填写的目标页面配置（targets 为空）。")


if __name__ == "__main__":
    main()
