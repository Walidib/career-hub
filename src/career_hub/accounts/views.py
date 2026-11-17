"""Sign-in and sign-out pages."""

# HTTPStatus names the status codes: HTTPStatus.FOUND is 302 (a redirect).
from http import HTTPStatus

# abort(400) stops the request and shows the 400 error page.
# render_template fills a Jinja template with values and returns the HTML.
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask.typing import ResponseReturnValue
from werkzeug.wrappers import Response

from career_hub.accounts.auth import current_user, is_safe_redirect, log_in, log_out
from career_hub.accounts.forms import SignInForm, SignOutForm
from career_hub.accounts.service import authenticate
from career_hub.db import get_session
from career_hub.security import limiter

# The blueprint's name, "auth", prefixes its endpoints: url_for("auth.sign_in").
bp = Blueprint("auth", __name__)

SIGN_IN_FAILED = "Email or password is incorrect."
FORM_EXPIRED = "The form expired. Please try again."

# Failed sign-ins allowed per IP address. Several limits separated by ";"
# all apply: a burst limit per minute and a slower one per hour.
SIGN_IN_LIMITS = "5 per minute; 20 per hour"


def _sign_in_failed(response: Response) -> bool:
    """Count a request against the limit only if it didn't sign in.

    A successful sign-in redirects (302); anything else is a failed attempt.
    """
    return response.status_code != HTTPStatus.FOUND


def _after_sign_in_url() -> str:
    """Where to go after signing in: `next` if it's a safe path, else the dashboard."""
    # request.args holds the query string: "?next=/owner/" gives "/owner/".
    target = request.args.get("next")
    # A conditional expression: `A if condition else B`.
    return target if target and is_safe_redirect(target) else url_for("owner.dashboard")


# methods=["GET", "POST"]: GET shows the form, POST receives the submitted form.
# @limiter.limit applies the limits to this route. methods=["POST"] counts
# only form submissions (just viewing the form is free), and deduct_when
# counts only the submissions that failed. Once over the limit, Flask-Limiter
# answers 429 Too Many Requests without running the view.
@bp.route("/sign-in", methods=["GET", "POST"])
@limiter.limit(SIGN_IN_LIMITS, methods=["POST"], deduct_when=_sign_in_failed)
def sign_in() -> ResponseReturnValue:
    """Show the sign-in form, and sign the owner in when it's submitted correctly."""
    if current_user() is not None:
        return redirect(_after_sign_in_url())

    form = SignInForm.from_request()
    if request.method == "POST":
        # validate() runs every field's validators and the CSRF check.
        if form.validate():
            # form.email.data is the submitted value, or None; `or ""` turns
            # None into an empty string so the types match.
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
            # Returning (html, 400) sends the page with status code 400.
            return render_template("accounts/sign_in.html", form=form), 400

    # `form=form` makes the form available as `form` inside the template.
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
