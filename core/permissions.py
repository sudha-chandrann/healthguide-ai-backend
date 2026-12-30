from functools import wraps

from django.http import JsonResponse


def admin_error(request):
    """Return an error response if the user is not an admin, otherwise None."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Please log in."}, status=401)
    if not request.user.is_staff:
        return JsonResponse({"error": "Only an admin can do this."}, status=403)
    return None


def admin_only(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        return admin_error(request) or view(request, *args, **kwargs)

    return wrapper


def login_required_json(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Please log in."}, status=401)
        return view(request, *args, **kwargs)

    return wrapper