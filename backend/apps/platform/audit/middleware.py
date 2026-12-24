import uuid


class AuditRequestMiddleware:
    """Attach a request_id for correlation with audit records. Reuses the id
    set by apps.departments.ops RequestContextMiddleware, so logs and audit records match."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(request, "request_id", None):
            request.request_id = str(uuid.uuid4())
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        return response
