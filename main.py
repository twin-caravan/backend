"""FastAPI entry point and HTTP contract validation."""

import os
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from jsonschema import Draft202012Validator

from config import ROOT, SPEC
from errors import ApiError, fail
from marketplace import handle
from storage import database

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "FRONTEND_ORIGIN", "http://localhost:5173,http://127.0.0.1:5173"
    )
    .replace(" ", "")
    .split(","),
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
app.mount("/assets", StaticFiles(directory=ROOT / "assets"), name="assets")


@app.exception_handler(ApiError)
async def errors(request, exc):
    return JSONResponse(
        {"error": {"code": exc.code, "message": exc.message, "requestId": uuid4().hex}},
        status_code=exc.status,
        headers={"Cache-Control": "no-store"},
    )


def endpoint(operation):
    schema = (
        operation.get("requestBody", {})
        .get("content", {})
        .get("application/json", {})
        .get("schema")
    )
    validator = (
        Draft202012Validator({**schema, "components": SPEC["components"]})
        if schema
        else None
    )

    async def run(request: Request, response: Response):
        body = {}
        if validator:
            try:
                body = await request.json()
            except ValueError:
                fail("INVALID_JSON", 400)
            error = next(validator.iter_errors(body), None)
            if error:
                fail("VALIDATION_ERROR", 422)
        result = await run_in_threadpool(
            handle,
            operation["operationId"],
            request,
            body,
            request.path_params.get("listingId"),
        )

        # Listings and account data can change after a consent or trade action.
        target = result if isinstance(result, Response) else response
        target.headers["Cache-Control"] = "no-store"
        return result

    return run


@app.get("/health")
def health():
    with database():
        return {"ok": True}


for path, operations in SPEC["paths"].items():
    if path.startswith("/api/"):
        for method, operation in operations.items():
            status = 201 if "201" in operation["responses"] else 200
            app.add_api_route(
                path,
                endpoint(operation),
                methods=[method.upper()],
                status_code=status,
                name=operation["operationId"],
            )


app.openapi = lambda: {
    **SPEC,
    "paths": {p: o for p, o in SPEC["paths"].items() if p.startswith("/api/")},
}
