from __future__ import annotations

import json
import re
from pathlib import Path

from rapidfuzz import fuzz

from task_assistant.schemas import EmployeeRecord, MentionResolution
from task_assistant.services.errors import EmployeeDirectoryError

_NORMALIZE_RE = re.compile(r"[^0-9a-zа-яё\s]+", re.IGNORECASE)


def normalize_employee_text(value: str) -> str:
    lowered = value.strip().lower().replace("ё", "е")
    cleaned = _NORMALIZE_RE.sub(" ", lowered)
    return " ".join(cleaned.split())


class EmployeeDirectory:
    def __init__(self, employees: list[EmployeeRecord]) -> None:
        if not employees:
            raise EmployeeDirectoryError("Employee directory is empty.")

        self._employees = employees
        self._lookup_index: dict[str, list[EmployeeRecord]] = {}
        self._employee_terms: dict[str, tuple[str, ...]] = {}
        self._build_indexes()

    @classmethod
    def from_file(cls, path: Path) -> "EmployeeDirectory":
        if not path.exists():
            raise EmployeeDirectoryError(
                f"Employee directory file not found: {path}. "
                "Create employees.json from employees.example.json."
            )

        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise EmployeeDirectoryError("Employee directory must be a JSON array.")

        employees: list[EmployeeRecord] = []
        for item in raw:
            if not isinstance(item, dict):
                raise EmployeeDirectoryError("Employee directory contains an invalid item.")

            key = str(item.get("id", "")).strip()
            full_name = str(item.get("full_name", "")).strip()
            email = str(item.get("email", "")).strip()
            aliases = tuple(
                str(alias).strip() for alias in item.get("aliases", []) if str(alias).strip()
            )

            if not key or not full_name or not email:
                raise EmployeeDirectoryError(
                    "Each employee must contain id, full_name, and email."
                )

            employees.append(
                EmployeeRecord(
                    key=key,
                    full_name=full_name,
                    email=email,
                    aliases=aliases,
                )
            )

        return cls(employees)

    @property
    def employees(self) -> tuple[EmployeeRecord, ...]:
        return tuple(self._employees)

    def prompt_catalog(self) -> str:
        lines = []
        for employee in self._employees:
            aliases = ", ".join(employee.aliases[:3]) if employee.aliases else "без псевдонимов"
            lines.append(f"- {employee.full_name} | aliases: {aliases}")
        return "\n".join(lines)

    def resolve_mentions(self, mentions: list[str]) -> MentionResolution:
        resolution = MentionResolution()
        seen_keys: set[str] = set()

        for mention in mentions:
            candidates = self._resolve_single(mention)
            if not candidates:
                resolution.unresolved_mentions.append(mention)
                continue

            if len(candidates) > 1:
                resolution.ambiguous_mentions[mention] = candidates
                continue

            employee = candidates[0]
            if employee.key not in seen_keys:
                resolution.resolved.append(employee)
                seen_keys.add(employee.key)

        return resolution

    def _resolve_single(self, mention: str) -> list[EmployeeRecord]:
        normalized = normalize_employee_text(mention)
        if not normalized:
            return []

        exact_matches = self._deduplicate(self._lookup_index.get(normalized, []))
        if exact_matches:
            return exact_matches

        scored: list[tuple[int, EmployeeRecord]] = []
        for employee in self._employees:
            score = max(
                fuzz.WRatio(normalized, term)
                for term in self._employee_terms[employee.key]
            )
            scored.append((score, employee))

        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored or scored[0][0] < 78:
            return []

        top_score = scored[0][0]
        close_matches = self._deduplicate(
            [employee for score, employee in scored if score >= top_score - 3]
        )

        if len(close_matches) == 1:
            return close_matches

        return close_matches[:3]

    def _build_indexes(self) -> None:
        for employee in self._employees:
            terms = self._build_lookup_terms(employee)
            self._employee_terms[employee.key] = tuple(sorted(terms))
            for term in terms:
                self._lookup_index.setdefault(term, []).append(employee)

    def _build_lookup_terms(self, employee: EmployeeRecord) -> set[str]:
        parts = employee.full_name.split()
        candidates = {employee.full_name, *employee.aliases}
        if parts:
            candidates.add(parts[0])
        if len(parts) >= 2:
            candidates.add(f"{parts[0]} {parts[1]}")

        return {
            normalized
            for normalized in (normalize_employee_text(candidate) for candidate in candidates)
            if normalized
        }

    @staticmethod
    def _deduplicate(items: list[EmployeeRecord]) -> list[EmployeeRecord]:
        seen: set[str] = set()
        result: list[EmployeeRecord] = []
        for item in items:
            if item.key in seen:
                continue
            seen.add(item.key)
            result.append(item)
        return result

