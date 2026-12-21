from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Disable scheduler during tests and use isolated temp DB
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["AUTO_SYNC_MINUTES"] = "0"

from app.collectors.registry import seed_sources  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Company, FilterRule, Vacancy  # noqa: E402
from app.pipeline.deduplicator import RawVacancy, ingest_raw_vacancies  # noqa: E402
from app.pipeline.normalizer import HIDDEN_COMPANY_PLACEHOLDER  # noqa: E402
from app.pipeline.scorer import score_vacancy  # noqa: E402


@pytest.fixture()
def db_session():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_engine(f"sqlite:///{tmp.name}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSession()
    seed_sources(session)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        os.unlink(tmp.name)


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def test_scoring_part_time_chat_vs_strict_fulltime_calls():
    now = datetime.now(timezone.utc)
    comp = Company(
        name="Acme SaaS",
        normalized_name="acme saas",
        domain="acmesaas.io",
        is_hidden_placeholder=False,
    )
    good = Vacancy(
        title="Специалист чат-поддержки (подработка)",
        normalized_title="специалист чат поддержки",
        company_id=1,
        description=(
            "Частичная занятость, 3-4 часа в день, гибкий график, вечерние смены. "
            "Только тикеты и переписка в чате без звонков. Почасовая оплата. "
            "Стабильная продуктовая команда, подробный онбординг и понятные KPI для новичков и специалистов."
        ),
        salary_min=40000,
        salary_max=55000,
        salary_currency="RUB",
        salary_text="40 000 - 55 000 ₽",
        employment_type="part_time",
        work_format="async_chat",
        is_remote=True,
        geo_tag="РФ / СНГ",
        published_at=now - timedelta(days=1),
        repost_count=1,
        source_trusted_employer=True,
    )
    bad = Vacancy(
        title="Оператор колл-центра (холодные звонки)",
        normalized_title="оператор колл центра",
        company_id=1,
        description="Полная занятость 5/2 с 9 до 18, исходящие звонки на линии, мониторинг экрана через Hubstaff.",
        employment_type="full_time",
        work_format="full_day",
        is_remote=True,
        geo_tag="РФ / СНГ",
        published_at=now - timedelta(days=60),
        repost_count=4,
    )

    s_good = score_vacancy(good, comp, [], now=now)
    s_bad = score_vacancy(bad, comp, [], now=now)

    assert s_good.trust_score >= 9.0
    assert s_good.compat_score >= 9.0
    assert s_bad.compat_score <= 2.5
    assert s_bad.trust_score <= 3.5
    assert any(f["code"] == "calls_or_tracker" for f in s_bad.compat_flags)
    assert any(f["code"] == "frequent_reposts" for f in s_bad.red_flags)


def test_scoring_scam_and_hirify_hidden_placeholder():
    now = datetime.now(timezone.utc)
    hidden_comp = Company(
        name=HIDDEN_COMPANY_PLACEHOLDER,
        normalized_name="__hidden_hirify__",
        is_hidden_placeholder=True,
    )
    normal_hirify = Vacancy(
        title="Customer Support Specialist",
        normalized_title="customer support specialist",
        company_id=1,
        description="Remote email and ticket customer support role with async workflow.",
        employment_type="part_time",
        work_format="async_chat",
        is_remote=True,
        geo_tag="Worldwide",
        published_at=now - timedelta(days=2),
        repost_count=1,
    )
    s_hirify = score_vacancy(normal_hirify, hidden_comp, [], now=now)
    assert s_hirify.trust_score == 6.0  # 6.0 base - 0.5 (hidden) + 0.5 (fresh)
    assert any(f["code"] == "hirify_hidden_company" for f in s_hirify.red_flags)
    assert not any(f["code"].startswith("scam_") for f in s_hirify.red_flags)

    scam_comp = Company(name="Quick Cash", normalized_name="quick cash", is_hidden_placeholder=False)
    scam_vac = Vacancy(
        title="Менеджер WB без опыта от 150000",
        normalized_title="менеджер wb без опыта от 150000",
        company_id=2,
        description="Менеджер Wildberries без опыта, доход с первого дня, выкуп товаров и платное обучение!",
        salary_min=150000,
        salary_currency="RUB",
        salary_text="от 150 000 ₽",
        is_remote=True,
        geo_tag="РФ / СНГ",
        published_at=now,
    )
    s_scam = score_vacancy(scam_vac, scam_comp, [], now=now)
    assert s_scam.trust_score <= 1.0
    assert any(f["code"] == "scam_marketplace_cards" for f in s_scam.red_flags)
    assert any(f["code"] == "scam_crypto_drop" for f in s_scam.red_flags)


def test_cross_source_deduplication(db_session):
    items = [
        RawVacancy(
            source="hirehi",
            external_id="hh-101",
            url="https://hirehi.ru/devops/support-101",
            title="Специалист технической поддержки (L1)",
            company_name="ООО Ромашка Тех",
            description="Удалённо, чат-поддержка клиентов.",
            salary_text="~ 45 000 ₽",
            geo_raw="удалённо по РФ",
        ),
        RawVacancy(
            source="habr",
            external_id="habr-202",
            url="https://career.habr.com/vacancies/202",
            title="Специалист технической поддержки (L1)",
            company_name="Ромашка Тех",
            description=(
                "Удалённая работа, тикеты и чат-поддержка без звонков. "
                "Частичная занятость или гибкий вечерний график 4 часа в день. "
                "Оформление по договору, дружная команда и быстрый онбординг."
            ),
            geo_raw="РФ / СНГ",
        ),
    ]
    stats = ingest_raw_vacancies(db_session, items)
    assert stats.created == 1
    assert stats.deduplicated == 1

    vacs = db_session.query(Vacancy).all()
    assert len(vacs) == 1
    assert len(vacs[0].sources) == 2
    assert {s.source for s in vacs[0].sources} == {"hirehi", "habr"}
    assert vacs[0].salary_min == 45000
    assert "без звонков" in vacs[0].description


def test_hidden_hirify_companies_do_not_falsely_merge(db_session):
    items = [
        RawVacancy(
            source="hirify",
            external_id="1",
            url="https://hirify.me/jobs/1-customer-support",
            title="Customer Support Specialist",
            company_name=HIDDEN_COMPANY_PLACEHOLDER,
            is_hidden_company_placeholder=True,
            geo_raw="Worldwide",
        ),
        RawVacancy(
            source="hirify",
            external_id="2",
            url="https://hirify.me/jobs/2-customer-support",
            title="Customer Support Specialist",
            company_name=HIDDEN_COMPANY_PLACEHOLDER,
            is_hidden_company_placeholder=True,
            geo_raw="Worldwide",
        ),
    ]
    stats = ingest_raw_vacancies(db_session, items)
    assert stats.created == 2
    assert stats.deduplicated == 0


def test_tracker_transitions_and_company_penalties(client, db_session):
    imp = client.post(
        "/api/vacancies/import",
        json={
            "title": "Async Chat Support",
            "company_name": "Ghost Corp",
            "description": "Part-time chat support, async tickets, flexible hours, no calls.",
            "salary_text": "$20/hr",
        },
    )
    assert imp.status_code == 200
    vac = imp.json()
    vid = vac["id"]
    orig_trust = vac["trust_score"]

    # Mark applied -> sets followup_at
    r1 = client.patch(f"/api/vacancies/{vid}/status", json={"status": "applied"})
    assert r1.status_code == 200
    assert r1.json()["applied_at"] is not None
    assert r1.json()["followup_at"] is not None

    # Mark ghosted -> increments ghost_count and lowers trust_score
    r2 = client.patch(f"/api/vacancies/{vid}/status", json={"status": "ghosted"})
    assert r2.status_code == 200
    assert r2.json()["company"]["ghost_count"] == 1
    assert r2.json()["trust_score"] < orig_trust

    # Mark scam -> blacklists company
    r3 = client.patch(f"/api/vacancies/{vid}/status", json={"status": "scam"})
    assert r3.status_code == 200
    assert r3.json()["company"]["is_blacklisted"] is True
    assert r3.json()["company"]["scam_reports"] == 1


def test_webhooks_and_custom_rules(client):
    wh1 = client.post(
        "/api/webhooks/hirify",
        json={
            "vacancies": [
                {
                    "id": "hf-900",
                    "title": "Support Moderator (part-time)",
                    "company": "Nordic App",
                    "description": "Email and chat support, flexible evening shifts, 3 hours daily.",
                    "salary_min": 800,
                    "salary_max": 1200,
                    "currency": "USD",
                    "global_remote": True,
                }
            ]
        },
    )
    assert wh1.status_code == 200
    assert wh1.json()["created"] == 1

    wh2 = client.post(
        "/api/webhooks/hirehi",
        json={
            "jobs": [
                {
                    "id": "hh-901",
                    "title": "Support Moderator (part-time)",
                    "company": "Nordic App",
                    "description": "Evening chat moderation shift.",
                    "url": "https://hirehi.ru/devops/901",
                }
            ]
        },
    )
    assert wh2.status_code == 200
    assert wh2.json()["deduplicated"] == 1

    listing = client.get("/api/vacancies?min_trust=0&min_compat=0").json()
    assert listing["total"] == 1
    orig_compat = listing["items"][0]["compat_score"]

    # Add stop word rule -> lowers score
    rule_resp = client.post("/api/rules", json={"kind": "stop_word", "value": "evening"})
    assert rule_resp.status_code == 200
    rule_id = rule_resp.json()["id"]

    updated = client.get("/api/vacancies?min_trust=0&min_compat=0").json()["items"][0]
    assert updated["compat_score"] < orig_compat

    del_resp = client.delete(f"/api/rules/{rule_id}")
    assert del_resp.status_code == 200


def test_boilerplate_fulltime_sales_not_inflated():
    from app.pipeline.normalizer import detect_employment_and_format

    now = datetime.now(timezone.utc)
    title = "New Business Account Executive - Nordics"
    desc = (
        "Join our global company with async culture and flexible PTO! "
        "You will manage customer contracts, lead exciting projects across EMEA, "
        "and collaborate via ticket workflows."
    )
    emp, fmt = detect_employment_and_format(title, desc, raw_emp="full_time")
    assert emp == "full_time"
    assert fmt != "async_chat"
    assert fmt != "flexible"

    comp = Company(name="GitLab", normalized_name="gitlab", domain="gitlab.com", is_hidden_placeholder=False)
    vac = Vacancy(
        title=title,
        normalized_title="new business account executive nordics",
        company_id=1,
        description=desc,
        employment_type=emp,
        work_format=fmt,
        is_remote=True,
        geo_tag="EMEA / EU",
        published_at=now,
        repost_count=1,
    )
    res = score_vacancy(vac, comp, [], now=now)
    codes = {f["code"] for f in res.compat_flags}
    assert "part_time" not in codes
    assert "flexible_shifts" not in codes
    assert "async_chat" not in codes
    assert "role_high_commitment" in codes
    assert "strict_fulltime" in codes
    assert res.compat_score <= 3.5


def test_us_remote_title_overrides_worldwide_and_global_prose():
    from app.pipeline.normalizer import detect_geo

    now = datetime.now(timezone.utc)
    title = "Intuit TurboTax, Customer Support Representative (US-REMOTE)"
    desc = "We are a global leader delivering tax solutions with flexible benefits."
    geo = detect_geo("Worldwide", f"{title} {desc}")
    assert geo == "US / Americas"

    comp = Company(name="Working Solutions", normalized_name="working solutions", is_hidden_placeholder=False)
    vac = Vacancy(
        title=title,
        normalized_title="intuit turbotax customer support representative us remote",
        company_id=1,
        description=desc,
        employment_type="project",
        work_format="unknown",
        is_remote=True,
        geo_tag=geo,
        published_at=now,
        repost_count=1,
    )
    res = score_vacancy(vac, comp, [], now=now)
    assert any(f["code"] == "geo_or_office_limit" for f in res.compat_flags)
    assert not any(f["code"] == "remote_confirmed" for f in res.compat_flags)


def test_real_russian_chat_part_time_ranks_above_fulltime_sales():
    now = datetime.now(timezone.utc)
    comp_a = Company(name="Tech Support Co", normalized_name="tech support co", is_hidden_placeholder=False)
    comp_b = Company(name="Corp Sales Inc", normalized_name="corp sales inc", is_hidden_placeholder=False)

    chat_vac = Vacancy(
        title="Специалист чат-поддержки",
        normalized_title="специалист чат поддержки",
        company_id=1,
        description="Подработка, гибкий график, вечерние смены. Только чаты и тикеты без звонков.",
        employment_type="part_time",
        work_format="async_chat",
        is_remote=True,
        geo_tag="РФ / СНГ",
        published_at=now,
        repost_count=1,
    )
    sales_vac = Vacancy(
        title="New Business Account Executive",
        normalized_title="new business account executive",
        company_id=2,
        description="Global company, exciting projects, flexible PTO, customer contracts.",
        employment_type="full_time",
        work_format="full_day",
        is_remote=True,
        geo_tag="EMEA / EU",
        published_at=now,
        repost_count=1,
    )

    s_chat = score_vacancy(chat_vac, comp_a, [], now=now)
    s_sales = score_vacancy(sales_vac, comp_b, [], now=now)
    assert s_chat.compat_score >= 8.5
    assert s_chat.compat_score > s_sales.compat_score + 5.0


def test_ru_typing_scam_and_private_recruiter():
    now = datetime.now(timezone.utc)
    comp = Company(
        name="Рекрутер Игорь",
        normalized_name="рекрутер игорь",
        is_hidden_placeholder=False,
    )
    vac = Vacancy(
        title="Перепечатка 56 страниц с рукописного текста в Word",
        normalized_title="перепечатка 56 страниц с рукописного текста в word",
        company_id=1,
        description="Нужен наборщик текста на дому, оплата после сдачи.",
        salary_min=100000,
        salary_max=100000,
        salary_currency="RUB",
        salary_text="100K ₽",
        employment_type="part_time",
        work_format="unknown",
        is_remote=True,
        geo_tag="РФ / СНГ",
        published_at=now,
        repost_count=1,
    )
    res = score_vacancy(vac, comp, [], now=now)
    codes = {f["code"] for f in res.red_flags}
    assert "scam_typing_job" in codes
    assert "private_recruiter" in codes
    assert res.trust_score <= 3.5


def test_telegram_public_html_parser_and_ad_filter():
    from app.collectors.telegram import parse_telegram_channel_html

    sample_theyseeku = """
    <div class="tgme_widget_message_wrap">
      <div class="tgme_widget_message" data-post="theyseeku/41580">
        <div class="tgme_widget_message_text">Специалист чат-поддержки<br/>от 60 000 до 80 000 ₽<br/>Финтех Альфа<br/><br/>О компании: Удалённая работа без звонков, гибкий график.<br/>Откликнуться: <a href="https://finder.work/vacancies/38961325">https://finder.work/vacancies/38961325</a></div>
        <time datetime="2026-12-21T11:00:00+00:00"></time>
      </div>
    </div>
    <div class="tgme_widget_message_wrap">
      <div class="tgme_widget_message" data-post="theyseeku/41581">
        <div class="tgme_widget_message_text">Курс со скидкой #реклама erid: 12345 Записывайся на интенсив по разработке уже сегодня и получи бонусы!</div>
        <time datetime="2026-12-21T11:05:00+00:00"></time>
      </div>
    </div>
    """
    items = parse_telegram_channel_html("theyseeku", sample_theyseeku)
    assert len(items) == 1
    assert items[0].title == "Специалист чат-поддержки"
    assert items[0].company_name == "Финтех Альфа"
    assert items[0].salary_text is not None and "60 000" in items[0].salary_text
    assert items[0].url == "https://finder.work/vacancies/38961325"

    sample_call = """
    <div class="tgme_widget_message_wrap">
      <div class="tgme_widget_message" data-post="call_rabota/1227">
        <div class="tgme_widget_message_text">#middle #100k #гибрид<br/><br/>Интерлизинг | Специалист технической поддержки (L1)<br/>до 110 000 ₽ за месяц<br/>Формат работы: гибрид (Москва)<br/>Прием обращений пользователей через Service Desk, почту и внутренний портал компании.</div>
        <time datetime="2026-12-21T10:40:54+00:00"></time>
      </div>
    </div>
    """
    items2 = parse_telegram_channel_html("call_rabota", sample_call)
    assert len(items2) == 1
    assert items2[0].company_name == "Интерлизинг"
    assert items2[0].title == "Специалист технической поддержки (L1)"
    assert items2[0].is_remote is False


def test_remotejob_parser_extracts_ogrn_salary_company_and_date():
    from app.collectors.remotejob import RemoteJobCollector

    html_sample = """
    <div class="vacancy_item">
      <div class="row">
        <div>
          <h2>
            <a href="/vacancy/show/1556039/administrator-po-rabote-s-otzyvami">Администратор по работе с отзывами</a>
            <small>21 декабря 2026,</small>
            <small><a href="https://remote-job.ru/search?companyName=ООО+Биз+Тех">ООО Биз Тех</a></small>
            <small><i class="fa fa-check" title="Работодатель подтвердил ОГРН / ОГРНИП"></i></small>
          </h2>
          <h3>от 80 000 до 100 000 руб.</h3>
          <p>Ответы на отзывы клиентов по согласованным правилам в удалённом формате.</p>
        </div>
      </div>
    </div>
    """
    items = RemoteJobCollector()._parse_html(html_sample, search_type="vacancy")
    assert len(items) == 1
    it = items[0]
    assert it.external_id == "vacancy-1556039"
    assert it.company_name == "ООО Биз Тех"
    assert it.salary_text == "от 80 000 до 100 000 руб."
    assert it.source_trusted_employer is True
    assert it.published_at is not None and it.published_at.year == 2026 and it.published_at.month == 12 and it.published_at.day == 21


def test_geekjob_parser_filters_non_remote_and_archived():
    from app.collectors.geekjob import GeekJobCollector

    raw = [
        {
            "id": "ok1",
            "position": "Специалист поддержки",
            "salary": "60K ₽",
            "country": "Россия",
            "city": None,
            "jobFormat": {"remote": True, "parttime": True, "inhouse": False},
            "log": {"modify": "21 декабря", "archived": None},
            "company": {"type": 1, "name": "ТехПродукт"},
            "sortOrder": "20261221120000",
        },
        {
            "id": "office1",
            "position": "Сисадмин в офис",
            "jobFormat": {"remote": False, "parttime": False, "inhouse": True},
            "log": {"archived": None},
            "company": {"type": 1, "name": "Завод"},
        },
        {
            "id": "arch1",
            "position": "Старая вакансия",
            "jobFormat": {"remote": True, "parttime": False},
            "log": {"archived": "2026-10-01"},
            "company": {"type": 1, "name": "Архив"},
        },
    ]
    items = GeekJobCollector()._parse_items(raw)
    assert len(items) == 1
    assert items[0].external_id == "ok1"
    assert items[0].employment_type == "part_time"
    assert items[0].source_trusted_employer is True
    assert items[0].published_at is not None and items[0].published_at.day == 21


