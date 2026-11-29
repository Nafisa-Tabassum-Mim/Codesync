from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.dependencies import get_current_user
from app.models.user import User
from app.schemas.security import (
    CodeValidationResponse,
    ProtectedExecuteRequest,
    ProtectedExecuteResponse,
    RateLimitStatusResponse,
    ValidationIssue,
)
from app.services import security_service

router = APIRouter(prefix="/api/security", tags=["security"])


@router.get("/rate-limit", response_model=RateLimitStatusResponse)
async def get_rate_limit_status(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
):
    """Return current user's execution rate-limit quota without consuming a run."""
    key = security_service.build_rate_limit_key(user.id, request)
    status = await security_service.execution_rate_limiter.get_status(key)
    for k, v in security_service.rate_limit_headers(status).items():
        response.headers[k] = v
    return status


@router.post("/validate", response_model=CodeValidationResponse)
async def validate_submission(
    req: ProtectedExecuteRequest,
    user: User = Depends(get_current_user),
):
    """Pre-flight validation for submission size, language allowlist, and shell safety."""
    issues: list[ValidationIssue] = []

    try:
        security_service.validate_execution_language(req.language)
    except security_service.UnsupportedLanguageError as exc:
        issues.append(ValidationIssue(code="UNSUPPORTED_LANGUAGE", message=str(exc)))

    try:
        security_service.sanitize_filename(req.filename)
    except security_service.ShellInjectionDetectedError as exc:
        issues.append(
            ValidationIssue(code=exc.pattern_code, message=str(exc), pattern=exc.pattern_code)
        )

    code_chars = len(req.sourceCode or "")
    code_bytes = len((req.sourceCode or "").encode("utf-8", errors="replace"))
    line_count = (req.sourceCode or "").count("\n") + 1 if req.sourceCode else 0

    try:
        metrics = security_service.validate_code_submission(req.sourceCode, req.stdin)
        code_chars = metrics.code_chars
        code_bytes = metrics.code_bytes
        line_count = metrics.line_count
    except security_service.EmptySubmissionError as exc:
        issues.append(ValidationIssue(code="EMPTY_CODE", message=str(exc)))
    except security_service.CodeSubmissionTooLargeError as exc:
        issues.append(ValidationIssue(code=exc.code, message=str(exc)))
    except security_service.ShellInjectionDetectedError as exc:
        issues.append(
            ValidationIssue(code=exc.pattern_code, message=str(exc), pattern=exc.pattern_code)
        )

    if req.sourceCode:
        try:
            security_service.scan_shell_injection(req.sourceCode, req.language.strip().lower())
        except security_service.ShellInjectionDetectedError as exc:
            issues.append(
                ValidationIssue(
                    code=exc.pattern_code,
                    message=str(exc),
                    pattern=exc.pattern_code,
                )
            )

    return CodeValidationResponse(
        valid=len(issues) == 0,
        code_chars=code_chars,
        code_bytes=code_bytes,
        line_count=line_count,
        max_chars=security_service.MAX_CODE_CHARS,
        max_bytes=security_service.MAX_CODE_BYTES,
        max_lines=security_service.MAX_LINE_COUNT,
        issues=issues,
        warnings=[],
    )


@router.post("/execute", response_model=ProtectedExecuteResponse)
async def execute_protected(
    req: ProtectedExecuteRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
):
    """Execute code under full Feature 13a security and abuse protection."""
    user_key = security_service.build_rate_limit_key(user.id, request)
    try:
        result = await security_service.execute_protected_code(
            req.language,
            req.sourceCode,
            user_key=user_key,
            filename=req.filename,
            stdin=req.stdin,
        )
    except security_service.CodeSubmissionTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except (
        security_service.EmptySubmissionError,
        security_service.UnsupportedLanguageError,
        security_service.ShellInjectionDetectedError,
    ) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except security_service.ConcurrencyLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": "2"},
        )
    except security_service.RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers=security_service.rate_limit_headers(
                exc.status, retry_after=exc.retry_after
            ),
        )

    for k, v in security_service.rate_limit_headers(result["rate_limit"]).items():
        response.headers[k] = v
    return result
