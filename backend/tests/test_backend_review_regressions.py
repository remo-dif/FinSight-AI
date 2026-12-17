from datetime import date

import httpx
import pytest
from fastapi import FastAPI, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.database import Base
from app.core.upload_body_limit import UploadBodyLimitMiddleware
from app.models.finance import Transaction
from app.models.user import User
from app.repositories import transactions


async def test_upload_body_limit_checks_headers_and_stream_before_parsing():
    app = FastAPI()
    app.add_middleware(UploadBodyLimitMiddleware, max_bytes=512)
    calls = []

    @app.post("/api/uploads")
    async def upload(file: UploadFile):
        calls.append(await file.read())
        return {"size": len(calls[-1])}

    async def oversized_stream():
        yield b"a" * 256
        yield b"b" * 257
        pytest.fail("The middleware read past the size limit")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for headers in ({}, {"content-length": "1"}):
            response = await client.post(
                "/api/uploads", content=oversized_stream(), headers=headers
            )
            assert response.status_code == 413
        response = await client.post("/api/uploads", content=b"a" * 513)
        assert response.status_code == 413
        assert calls == []
        response = await client.post("/api/uploads", files={"file": ("sample.txt", b"ok")})
        assert response.json() == {"size": 2}
        assert calls == [b"ok"]


def test_analysis_rejects_overflow_and_listing_breaks_date_ties(monkeypatch):
    monkeypatch.setattr(transactions, "MAX_ANALYSIS_ROWS", 2)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            owner = User(email="owner@example.invalid", full_name="Owner", password_hash="unused")
            db.add(owner)
            db.flush()
            rows = [
                Transaction(
                    user_id=owner.id,
                    posted_at=date(2025, month, 1),
                    merchant="Synthetic",
                    amount=-1,
                    currency="USD",
                    category="Other",
                )
                for month in (1, 2, 2)
            ]
            db.add_all(rows)
            db.flush()
            repo = transactions.TransactionRepository(db)
            with pytest.raises(ValueError, match="Analysis supports up to 2 transactions"):
                repo.rows_for_analysis(owner.id)
            _, scoped = repo.rows_for_analysis(owner.id, month="2025-02")
            assert len(scoped) == 2
            paged = [repo.list_for_user(owner.id, limit=1, offset=index)[0] for index in range(3)]
            assert paged == sorted(rows, key=lambda row: (row.posted_at, row.id), reverse=True)
    finally:
        engine.dispose()
