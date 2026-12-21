import argparse
import asyncio
import json
from pathlib import Path
import sys

from sqlalchemy import desc, func, select
from sqlalchemy.orm import selectinload

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.collectors.registry import seed_sources  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.models import Company, SourceConfig, Vacancy, utcnow  # noqa: E402
from app.schemas import SourceConfigOut, VacancyDetail  # noqa: E402
from app.services.sync import run_sync  # noqa: E402

DEFAULT_OUT = BACKEND_DIR.parent / "frontend" / "public" / "data"


def export_snapshot(out_dir: Path, do_sync: bool = False) -> None:
    init_db()
    with SessionLocal() as db:
        seed_sources(db)
        if do_sync:
            res = asyncio.run(run_sync(db))
            print(
                f"Sync complete: fetched={res.total_fetched} "
                f"created={res.total_created} dedup={res.total_deduplicated}"
            )

        combined = Vacancy.compat_score * 0.55 + Vacancy.trust_score * 0.45
        vacancies = list(
            db.scalars(
                select(Vacancy)
                .options(selectinload(Vacancy.company), selectinload(Vacancy.sources))
                .order_by(
                    desc(combined),
                    desc(func.coalesce(Vacancy.published_at, Vacancy.first_seen_at)),
                    desc(Vacancy.id),
                )
            ).all()
        )
        vac_dicts = []
        for vac in vacancies:
            d = VacancyDetail.model_validate(vac).model_dump(mode="json")
            # Keep public static snapshot clean of personal state
            d["status"] = "new"
            d["applied_at"] = None
            d["followup_at"] = None
            d["user_notes"] = ""
            d["company"]["is_blacklisted"] = False
            d["company"]["ghost_count"] = 0
            d["company"]["scam_reports"] = 0
            vac_dicts.append(d)

        sources = list(db.scalars(select(SourceConfig).order_by(SourceConfig.source)).all())
        src_dicts = [
            SourceConfigOut(
                source=cfg.source,
                display_name=cfg.display_name,
                description=cfg.description,
                enabled=cfg.enabled,
                mode="free",
                supports_api=cfg.supports_api,
                has_api_key=False,
                masked_api_key="",
                extra_config={},
                last_sync_at=cfg.last_sync_at,
                last_sync_status=cfg.last_sync_status,
                last_sync_message=cfg.last_sync_message,
                last_sync_count=cfg.last_sync_count,
            ).model_dump(mode="json")
            for cfg in sources
        ]

        comp_count = int(db.scalar(select(func.count(Company.id))) or 0)
        meta = {
            "generated_at": utcnow().isoformat(),
            "total_vacancies": len(vac_dicts),
            "total_companies": comp_count,
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "vacancies.json").write_text(
        json.dumps(vac_dicts, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (out_dir / "sources.json").write_text(
        json.dumps(src_dicts, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (out_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Exported {len(vac_dicts)} vacancies, {len(src_dicts)} sources, {comp_count} companies -> {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Job Radar DB to static JSON for GitHub Pages.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--from-db", action="store_true", help="Export from existing SQLite DB (default).")
    group.add_argument("--sync", action="store_true", help="Run live collector sync before exporting.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output directory for JSON snapshots.")
    args = parser.parse_args()
    export_snapshot(args.out, do_sync=args.sync)


if __name__ == "__main__":
    main()
