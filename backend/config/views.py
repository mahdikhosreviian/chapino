from django.http import JsonResponse
from django.utils.translation import gettext as _
from django.views.defaults import bad_request as default_bad_request
from django.views.defaults import page_not_found as default_page_not_found
from django.views.defaults import permission_denied as default_permission_denied
from django.views.defaults import server_error as default_server_error


def _is_api_request(request) -> bool:
    return request.path.startswith("/api/")


def _error_response(request, status: int, code: str, message: str) -> JsonResponse:
    request_id = getattr(request, "request_id", None)
    error = {
        "code": code,
        "message": message,
        "details": {"detail": message},
    }
    if request_id:
        error["request_id"] = request_id

    response = JsonResponse({"error": error}, status=status)
    if request_id:
        response["X-Request-ID"] = request_id
    return response


def api_bad_request(request, exception=None):
    if _is_api_request(request):
        return _error_response(request, 400, "bad_request", _("Bad request."))
    return default_bad_request(request, exception)


def api_forbidden(request, exception=None):
    if _is_api_request(request):
        return _error_response(
            request, 403, "permission_denied", _("Permission denied.")
        )
    return default_permission_denied(request, exception)


def api_not_found(request, exception=None):
    if _is_api_request(request):
        return _error_response(request, 404, "not_found", _("Not found."))
    return default_page_not_found(request, exception)


def api_server_error(request):
    if _is_api_request(request):
        return _error_response(
            request, 500, "server_error", _("Internal server error.")
        )
    return default_server_error(request)
