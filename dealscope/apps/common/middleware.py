from django.conf import settings


class ContentSecurityPolicyMiddleware:
    """Attach the configured Content-Security-Policy to HTML responses.

    JSON API responses are skipped. A header already set by a view is left alone.
    ``CSP_REPORT_ONLY=true`` switches to the report-only header (rollback switch).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not response.get("Content-Type", "").startswith("text/html"):
            return response
        header = "Content-Security-Policy-Report-Only" if settings.CSP_REPORT_ONLY else "Content-Security-Policy"
        if header not in response:
            response[header] = settings.CONTENT_SECURITY_POLICY
        return response
