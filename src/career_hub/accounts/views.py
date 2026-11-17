"""Sign-in and sign-out pages."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue

from career_hub.accounts.auth import current_user, is_safe_redirect, log_in, log_out
from career_hub.accounts.forms import SignInForm, SignOutForm
from career_hub.accounts.service import authenticate
from career_hub.db import get_session

bp = Blueprint("auth", __name__)

SIGN_IN_FAILED = "Email or password is incorrect."
FORM_EXPIRED = "The form expired. Please try again."


def _after_sign_in_url() -> str:
    """Where to go after signing in: `next` if it's a safe path, else the dashboard."""
    target = request.args.get("next")
    return target if target and is_safe_redirect(target) else url_for("owner.dashboard")


# methods=["GET", "POST"]: GET shows the form, POST receives the submitted form.
@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in() -> ResponseReturnValue:
    """Show the sign-in form, and sign the owner in when it's submitted correctly."""
    if current_user() is not None:
        return redirect(_after_sign_in_url())

    form = SignInForm.from_request()
    if request.method == "POST":
        if form.validate():
            user = authenticate(
                get_session(), email=form.email.data or "", password=form.password.data or ""
            )
            if user is not None:
                log_in(user)
                flash("Signed in.", "success")
                return redirect(_after_sign_in_url())
            flash(SIGN_IN_FAILED, "error")
        elif form.csrf_failed:
            flash(FORM_EXPIRED, "error")
            return render_template("accounts/sign_in.html", form=form), 400

    return render_template("accounts/sign_in.html", form=form)


# POST only: signing out changes state, so a link or image on another site
# (which can only make GET requests) can't trigger it.
@bp.post("/sign-out")
def sign_out() -> ResponseReturnValue:
    """Sign out, after checking the form's CSRF token."""
    if not SignOutForm.from_request().validate():
        abort(400)
    log_out()
    flash("Signed out.", "info")
    return redirect(url_for("pages.home"))
