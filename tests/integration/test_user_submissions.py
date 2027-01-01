"""Integration tests for Phase 5 A10 My Submissions & user isolation."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, get_db
from app.core.middleware import CSRF_COOKIE_NAME, InMemoryRateLimiter
from app.core.security import hash_password
from app.main import create_app
from app.models.events import Event, EventSubmission
from app.models.identity import Role, User
from app.models.platform import UploadedFile
from app.models.publishing import BookRegistration, PublishingEnquiry
from app.scripts.seed import run_seed


def _setup(tmp_path: Path):
    db_file = tmp_path / "subs_a10.db"
    db_url = f"sqlite:///{db_file}"
    root = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(root / "migrations"))
    alembic_cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(db_url)
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    with session_factory() as db:
        run_seed(db)
        user_role = db.scalar(select(Role).where(Role.name == "user"))
        ev = db.scalar(select(Event).limit(1))
        assert user_role is not None and ev is not None
        alice = User(
            email="alice@example.org",
            full_name="Alice",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        bob = User(
            email="bob@example.org",
            full_name="Bob",
            password_hash=hash_password("StrongPass!123"),
            is_active=True,
            email_verified=True,
            roles=[user_role],
        )
        db.add_all([alice, bob])
        db.flush()
        db.add(
            EventSubmission(
                reference_no="CRN-SUB-2026-00001",
                event_id=ev.id,
                user_id=alice.id,
                submission_type="abstract",
                title="Alice Kinase Abstract",
                presenting_author="Alice",
                track="Discovery",
                presentation_type="oral",
                status="submitted",
            )
        )
        enq_doc = UploadedFile(
            uuid="enq-file-uuid-0001",
            original_name="manuscript_draft.pdf",
            stored_path="2026/12/enq-file-uuid-0001.pdf",
            mime_type="application/pdf",
            size_bytes=2048,
            sha256="a" * 64,
            purpose="enquiry",
            uploaded_by=alice.id,
            is_public=False,
        )
        prop_doc = UploadedFile(
            uuid="prop-file-uuid-0001",
            original_name="book_proposal.docx",
            stored_path="2026/12/prop-file-uuid-0001.docx",
            mime_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            size_bytes=153600,
            sha256="b" * 64,
            purpose="enquiry",
            uploaded_by=alice.id,
            is_public=False,
        )
        proof_doc = UploadedFile(
            uuid="proof-file-uuid-0001",
            original_name="payment_receipt.png",
            stored_path="2026/12/proof-file-uuid-0001.png",
            mime_type="image/png",
            size_bytes=51200,
            sha256="c" * 64,
            purpose="receipt",
            uploaded_by=alice.id,
            is_public=False,
        )
        db.add_all([enq_doc, prop_doc, proof_doc])
        db.flush()

        db.add(
            PublishingEnquiry(
                reference_no="CRN-PUB-2026-00001",
                user_id=alice.id,
                applicant_json={
                    "full_name": "Dr. Alice Smith",
                    "email": "alice@example.org",
                    "mobile": "+919999900011",
                    "designation": "Professor",
                    "organization": "BioTech University",
                    "country": "India",
                },
                research_json={
                    "working_title": "Alice Editing Enquiry",
                    "discipline": "Bioinformatics",
                    "word_count": 4800,
                    "target_timeline": "2 weeks",
                    "research_summary": "Detailed language editing for protein folding study.",
                },
                services_json={
                    "selected_services": ["editing-proofreading"],
                    "preferred_package": "starter-edit",
                },
                additional_json={
                    "formatting_style": "APA 7th",
                    "target_audience": "Academic researchers",
                    "special_requirements": "Preserve table captions.",
                },
                file_ids_json=[enq_doc.id],
                contact_email="alice@example.org",
                status="new",
            )
        )
        db.add(
            BookRegistration(
                reference_no="CRN-BKR-2026-00001",
                user_id=alice.id,
                working_title="Alice BioData Book",
                subtitle="Methods & Protocols",
                genre_subject="Computational Biology",
                format="ebook",
                estimated_pages=280,
                language="English",
                co_authors="Dr. Alice Smith, Dr. Carol Ray",
                authors_json=[
                    {
                        "name": "Dr. Alice Smith",
                        "organization": "BioTech University",
                        "orcid": "0000-0001-1111-2222",
                        "email": "alice@example.org",
                        "whatsapp": "+919999900011",
                        "mailing_address": "10 Lab Lane, Pune",
                        "short_profile": "Leads computational genomics group.",
                        "is_corresponding": True,
                    },
                    {
                        "name": "Dr. Carol Ray",
                        "organization": "DataSci Lab",
                        "orcid": "",
                        "email": "carol@example.org",
                        "whatsapp": "+919999900022",
                        "mailing_address": "20 Code Park, Bengaluru",
                        "short_profile": "Statistical modeling specialist.",
                        "is_corresponding": False,
                    },
                ],
                synopsis="Comprehensive guide to biological data workflows.",
                package_slug="standard-book",
                proposal_file_id=prop_doc.id,
                payment_proof_file_id=proof_doc.id,
                attachment_ids_json=[prop_doc.id, proof_doc.id],
                contact_email="alice@example.org",
                status="submitted",
            )
        )
        db.commit()

    cfg = Settings(
        app_env="development",
        debug=True,
        secret_key="subs-a10-key-" + ("s" * 32),
        database_url=db_url,
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        session_cookie_secure=False,
    )
    app = create_app(
        cfg,
        rate_limiter=InMemoryRateLimiter(default_limit=500, rules=()),
        enable_trusted_hosts=False,
    )

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return app, engine


def _login(client: TestClient, email: str, password: str) -> None:
    client.get("/auth/login")
    csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
    assert (
        client.post(
            "/auth/login",
            data={"_csrf_token": csrf, "email": email, "password": password},
            follow_redirects=False,
        ).status_code
        == 303
    )


def test_my_submissions_sections_external_link_and_isolation(tmp_path: Path) -> None:
    app, engine = _setup(tmp_path)
    anon = TestClient(app)

    redir = anon.get("/dashboard/submissions", follow_redirects=False)
    assert redir.status_code == 303
    assert "next=%2Fdashboard%2Fsubmissions" in redir.headers["location"]

    alice = TestClient(app)
    _login(alice, "alice@example.org", "StrongPass!123")
    page = alice.get("/dashboard/submissions")
    assert page.status_code == 200
    assert "Alice Kinase Abstract" in page.text
    assert "Alice Editing Enquiry" in page.text
    assert "Dr. Alice Smith" in page.text
    assert "Bioinformatics" in page.text
    assert "APA 7th" in page.text
    assert "manuscript_draft.pdf" in page.text
    assert "Alice BioData Book" in page.text
    assert "Methods &amp; Protocols" in page.text
    assert "Computational Biology" in page.text
    assert "Dr. Carol Ray" in page.text
    assert "0000-0001-1111-2222" in page.text
    assert "Corresponding" in page.text
    assert "book_proposal.docx" in page.text
    assert "payment_receipt.png" in page.text
    assert "Proposal / Sample Chapter" in page.text
    assert "Payment Proof" in page.text
    assert "/dashboard/documents/" in page.text
    assert "https://curevitajournals.com/login" in page.text
    assert 'rel="noopener noreferrer"' in page.text

    bob = TestClient(app)
    _login(bob, "bob@example.org", "StrongPass!123")
    bob_page = bob.get("/dashboard/submissions")
    assert bob_page.status_code == 200
    assert "Alice Kinase Abstract" not in bob_page.text
    assert "Alice Editing Enquiry" not in bob_page.text
    assert "Alice BioData Book" not in bob_page.text

    engine.dispose()
