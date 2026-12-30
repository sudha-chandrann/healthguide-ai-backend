import json

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST


def user_data(user, status=200):
    return JsonResponse(
        {
            "username": user.get_username(),
            "name": getattr(user, "first_name", ""),
            "is_authenticated": user.is_authenticated,
            "is_admin": user.is_staff,
        },
        status=status,
    )


def error(message, status=400):
    return JsonResponse({"error": message}, status=status)


def read_json(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@require_POST
def register(request):
    data = read_json(request)
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    name = str(data.get("name", "")).strip()[:150]
    email = str(data.get("email", "")).strip().lower()
    if not username or not password:
        return error("Send username and password.")

    if email:
        try:
            validate_email(email)
        except ValidationError:
            return error("Enter a valid email address.")
        if User.objects.filter(email__iexact=email).exists():
            return error("An account with this email already exists.")

    form = UserCreationForm(
        {"username": username, "password1": password, "password2": password},
        instance=User(first_name=name, email=email),
    )
    if not form.is_valid():
        messages = [m for errors in form.errors.values() for m in errors]
        return error(" ".join(dict.fromkeys(messages))) # type: ignore

    user = form.save()  # a normal user, never an admin
    login(request, user)
    return user_data(user, status=201)


@require_POST
def login_view(request):
    data = read_json(request)
    username, password = data.get("username"), data.get("password")
    if not username or not password:
        return error("Send username and password.")
    user = authenticate(request, username=str(username), password=str(password))
    if user is None:
        return error("Wrong username or password.", 401)
    login(request, user)
    return user_data(user)


@require_POST
def logout_view(request):
    logout(request)
    return user_data(request.user)


@ensure_csrf_cookie
@require_GET
def me(request):
    return user_data(request.user)