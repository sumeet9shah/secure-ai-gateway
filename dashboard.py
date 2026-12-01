import streamlit as st
import requests
import pandas as pd
import altair as alt
import jwt
import os
from dotenv import load_dotenv
import time
load_dotenv()

if "TOKEN" not in st.session_state:
	st.session_state["TOKEN"] = None
if "ROLES" not in st.session_state:
	st.session_state["ROLES"] = []
if "REFRESH_TOKEN" not in st.session_state:
	st.session_state["REFRESH_TOKEN"] = None
if "EXPIRES_AT" not in st.session_state:
	st.session_state["EXPIRES_AT"] = 0
if "USERNAME" not in st.session_state:
	st.session_state["USERNAME"] = None

# Roles this app knows about. Keycloak also adds its own default roles
# (offline_access, uma_authorization, default-roles-...), which are hidden.
APP_ROLES = ["admin", "analyst", "user"]

st.set_page_config(page_title="Secure AI Gateway Dashboard", layout="wide")

BASE_URL = os.getenv("BASE_URL")
KEYCLOAK_URL = os.getenv("KEYCLOAK_URL")
REALM = os.getenv("REALM")
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")

TOKEN_URL = f"{KEYCLOAK_URL}/realms/{REALM}/protocol/openid-connect/token"

def save_tokens(token_json):
	"""Store the tokens from Keycloak, and the user's name and roles from the access token.
	Used both at login and on every refresh, so role changes in Keycloak are picked up."""
	st.session_state["TOKEN"] = token_json["access_token"]
	st.session_state["REFRESH_TOKEN"] = token_json.get("refresh_token")
	st.session_state["EXPIRES_AT"] = time.time() + token_json["expires_in"] - 30
	# Only used to choose which page to show; the API verifies the signature itself.
	decoded_token = jwt.decode(token_json["access_token"], options={"verify_signature": False})
	st.session_state["ROLES"] = decoded_token.get("realm_access", {}).get("roles", [])
	st.session_state["USERNAME"] = decoded_token.get("preferred_username")

def logout(message=None):
	st.session_state["TOKEN"] = None
	st.session_state["REFRESH_TOKEN"] = None
	st.session_state["EXPIRES_AT"] = 0
	st.session_state["ROLES"] = []
	st.session_state["USERNAME"] = None
	if message:
		st.session_state["LOGIN_MESSAGE"] = message
	st.rerun()

def bar_chart(df, x, y, x_title, y_title, order=None):
	"""Bar chart drawn by the browser (fast), keeping the categories in the given order."""
	chart = alt.Chart(df).mark_bar().encode(
		x=alt.X(f"{x}:N", title=x_title, sort=order, axis=alt.Axis(labelAngle=0)),
		y=alt.Y(f"{y}:Q", title=y_title, axis=alt.Axis(tickMinStep=1)),
		tooltip=[x, y]
	).properties(height=300)
	st.altair_chart(chart, width="stretch")

SESSION_EXPIRED = "Your session expired. Please log in again."

def refresh_access_token():
	"""Get a new access token with the refresh token. Returns True if it worked."""
	refresh_token = st.session_state.get("REFRESH_TOKEN")
	if not refresh_token:
		return False
	try:
		r = requests.post(TOKEN_URL, data={
			"grant_type": "refresh_token",
			"client_id": CLIENT_ID,
			"client_secret": CLIENT_SECRET,
			"refresh_token": refresh_token
		}, timeout=15)
	except requests.exceptions.RequestException:
		return False
	if r.status_code != 200:
		return False      # refresh token expired or session ended in Keycloak
	save_tokens(r.json())
	return True

def api_request(method, path, **kwargs):
	"""Call the gateway API with the current token.

	Refreshes the access token quietly when it has expired. Logs the user out
	(back to the login page) only when the session can no longer be refreshed."""
	# 1. Token known to be expired: refresh before calling.
	if time.time() >= st.session_state.get("EXPIRES_AT", 0):
		if not refresh_access_token():
			logout(SESSION_EXPIRED)

	def send():
		headers = {"Authorization": f"Bearer {st.session_state['TOKEN']}"}
		return requests.request(method, f"{BASE_URL}{path}", headers=headers, timeout=130, **kwargs)

	try:
		response = send()
		# 2. The API can still reject the token (e.g. session ended in Keycloak): refresh once and retry.
		if response.status_code == 401:
			if refresh_access_token():
				response = send()
			if response.status_code == 401:
				logout(SESSION_EXPIRED)
	except requests.exceptions.RequestException:
		st.error("The gateway API is not reachable. Check that it is running (restart_api.sh).")
		st.stop()
	return response

def error_detail(response):
	"""The API's own error message, if it sent one."""
	try:
		return response.json().get("detail") or f"HTTP {response.status_code}"
	except ValueError:
		return f"HTTP {response.status_code}"

def keycloak_login(username, password):
	"""Ask Keycloak for tokens. Returns (token_json, None) or (None, error message)."""
	try:
		token_response = requests.post(
			TOKEN_URL,
			headers={"Content-Type": "application/x-www-form-urlencoded"},
			data={
				"client_id": CLIENT_ID,
				"client_secret": CLIENT_SECRET,
				"username": username,
				"password": password,
				"grant_type": "password"
			},
			timeout=15
		)
	except requests.exceptions.RequestException:
		return None, "Login service is not reachable. If Keycloak was just started, wait a minute and try again."

	if token_response.status_code == 200:
		return token_response.json(), None
	if token_response.status_code in (400, 401):
		return None, "Wrong username or password."
	return None, f"Login failed (Keycloak answered HTTP {token_response.status_code})."


if st.session_state["TOKEN"] is None:
	# Everything on the login page lives in this placeholder, so it can be
	# cleared at once after a successful login instead of fading out slowly.
	login_page = st.empty()
	with login_page.container():
		st.title("Secure AI Gateway")
		st.subheader("Login")
		if "LOGIN_MESSAGE" in st.session_state:
			st.warning(st.session_state.pop("LOGIN_MESSAGE"))

		# A form sends username and password together, once, on the button or on Enter.
		with st.form("login_form"):
			username = st.text_input("Username")
			password = st.text_input("Password", type="password")
			submitted = st.form_submit_button("Login", type="primary")

		if submitted:
			if not username or not password:
				st.error("Please enter your username and password.")
				st.stop()

			with st.spinner("Signing in..."):
				token_json, error = keycloak_login(username, password)

			if error:
				st.error(error)
				st.stop()

			save_tokens(token_json)

	if submitted:
		login_page.empty()
		st.rerun()
	st.stop()
else:
	st.sidebar.title("Navigation")
	app_roles = [role.title() for role in APP_ROLES if role in st.session_state["ROLES"]]
	st.sidebar.markdown(f"**Logged in as:** {st.session_state['USERNAME'] or 'unknown'}")
	st.sidebar.markdown(f"**Role:** {', '.join(app_roles) or 'none'}")

	if "admin" in st.session_state["ROLES"]:

		st.title("Admin Security Dashboard")

		stats_response = api_request("GET", "/stats")                 # step 4

		if stats_response.status_code == 200:
			stats_data = stats_response.json()["stats"]

			col1,col2,col3,col4,col5 = st.columns(5)
			col1.metric("Total Requests", stats_data["total_requests"])
			col2.metric("Allowed Requests", stats_data["allowed_requests"])
			col3.metric("Blocked Requests", stats_data["blocked_requests"])
			col4.metric("Critical Attacks", stats_data["critical_attacks"])
			col5.metric("Avg Quality Score", stats_data["avg_quality_score"])

			st.divider()

			row1_col1, row1_col2 = st.columns(2)

			with row1_col1:
				st.subheader("Request Distribution")
				distribution_df = pd.DataFrame({
					"Status": ["Allowed", "Blocked", "Error"],
					"Requests": [
						stats_data["allowed_requests"],
						stats_data["blocked_requests"],
						stats_data.get("error_requests", 0)    # .get: works with an older API too
					]
				})
				bar_chart(distribution_df, "Status", "Requests", "Status", "Requests", order=["Allowed", "Blocked", "Error"])

			with row1_col2:
				st.subheader("Severity Distribution")
				severity_order = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
				severity_data = stats_data["severity_distribution"]
				severity_df = pd.DataFrame({
					"Severity": severity_order,
					"Count": [severity_data.get(level, 0) for level in severity_order]
				})
				bar_chart(severity_df, "Severity", "Count", "Severity", "Count", order=severity_order)

			st.divider()

			row2_col1, row2_col2 = st.columns(2)

			with row2_col1:
				st.subheader("Top Active Users")
				top_users = [user for user in stats_data["top_users"] if user["username"] is not None]
				if top_users:
					users_df = pd.DataFrame(top_users).rename(columns={"username": "User", "request_count": "Requests"})
					bar_chart(users_df, "User", "Requests", "User", "Requests", order="-y")
				else:
					st.info("No requests yet.")

			with row2_col2:
				st.subheader("Request Timeline")
				timeline_data = stats_data["request_timeline"]
				if timeline_data:
					timeline_df = pd.DataFrame(timeline_data).rename(columns={"time": "Time", "requests": "Requests"})
					st.line_chart(timeline_df, x="Time", y="Requests", height=300)
				else:
					st.info("No requests yet.")

			st.divider()

			st.subheader("Audit Logs")
			audit_response = api_request("GET", "/audit")

			if audit_response.status_code == 200:
				audit_logs = audit_response.json()["logs"]

				with st.sidebar.expander("Filters", expanded=True):
					usernames = list(set(log["username"] for log in audit_logs if log["username"] is not None))
					selected_user = st.selectbox("Flter by Username", ["All"] + usernames)
					selected_severity = st.selectbox("Filter by Severity", ["All", "LOW", "MEDIUM", "HIGH", "CRITICAL"])
					selected_status = st.selectbox("Filter by Status", ["All", "allowed", "blocked", "error"])

				filtered_logs = audit_logs
				if selected_user != "All":
					filtered_logs = [log for log in filtered_logs if log["username"] == selected_user]
				if selected_severity != "All":
					filtered_logs = [log for log in filtered_logs if log["severity"] == selected_severity]
				if selected_status != "All":
					filtered_logs = [log for log in filtered_logs if log["status"] == selected_status]

				audit_df = pd.DataFrame(filtered_logs)
				preferred_cols = ["id","timestamp","username","prompt","status","threat_score","quality_score","severity","detected_patterns","quality_issues","model"]
				display_cols = [c for c in preferred_cols if c in audit_df.columns]
				st.dataframe(audit_df[display_cols] if display_cols else audit_df,width="stretch")
			else:
				st.error("Failed to load audit logs")

			st.divider()

			st.subheader("Blocked Prompt Attacks")
			blocked_response = api_request("GET", "/blocked")

			if blocked_response.status_code == 200:
				blocked_logs = blocked_response.json()["blocked_logs"]
				if selected_user != "All":
					blocked_logs = [log for log in blocked_logs if log["username"] == selected_user]
				if selected_severity != "All":
					blocked_logs = [log for log in blocked_logs if log["severity"] == selected_severity]
				if blocked_logs:
					blocked_df = pd.DataFrame(blocked_logs)
					preferred_blocked_cols = ["id","timestamp","username","prompt","threat_score","quality_score","severity","detected_patterns","quality_issues"]
					display_blocked_cols = [c for c in preferred_blocked_cols if c in blocked_df.columns]
					st.dataframe(blocked_df[display_blocked_cols] if display_blocked_cols else blocked_df,width="stretch")
				else:
					st.info("No blocked prompts match the current filters.")
			else:
				st.error("Failed to load blocked logs")
		else:
			st.error("Failed to load stats")

	elif "analyst" in st.session_state["ROLES"]:
		st.title("Analyst Security Dashboard")
		stats_response = api_request("GET", "/stats")
		if stats_response.status_code == 200:
			stats_data = stats_response.json()['stats']
			col1,col2,col3,col4 = st.columns(4)
			col1.metric("Total Requests", stats_data["total_requests"])
			col2.metric("Blocked Requests", stats_data["blocked_requests"])
			col3.metric("Critical Attacks", stats_data["critical_attacks"])
			col4.metric("Avg Quality Score", stats_data["avg_quality_score"])
		else:
			st.error(f"Failed to load stats: {error_detail(stats_response)}")
		st.divider()

		st.subheader("Blocked Prompt Attacks")
		blocked_response = api_request("GET", "/blocked")

		if blocked_response.status_code == 200:
			blocked_logs = blocked_response.json()["blocked_logs"]
			st.metric("Total Blocked", len(blocked_logs))

			if blocked_logs:
				blocked_df = pd.DataFrame(blocked_logs)
				preferred_cols = ["id","timestamp","username","prompt","threat_score","quality_score","severity","detected_patterns","quality_issues"]
				display_cols = [c for c in preferred_cols if c in blocked_df.columns]
				st.dataframe(blocked_df[display_cols] if display_cols else blocked_df,width="stretch")
			else:
				st.info("No blocked prompts found")
		else:
			st.error("Failed to load blocked logs")

	elif "user" in st.session_state["ROLES"]:
		st.title("Secure AI Assistant")
		user_prompt = st.text_area("Enter Prompt")

		if st.button("Send"):
			with st.spinner("Checking the prompt and waiting for the model..."):
				response = api_request("POST", "/chat", json={"prompt": user_prompt})
			if response.status_code == 200:
				data = response.json()
				if data["blocked"]:
					st.error("Prompt Blocked")
					st.write(f"**Reason:** {data['reason']}")
					st.write(f"**Treat Score:** {data['threat_score']}")
					st.write(f"**Quality Score:** {data['quality_score']}")
					st.write(f"**Severity:** {data['severity']}")
					if data.get("detected_patterns"):
						st.write(f"**Detected Patterns:** {', '.join(data['detected_patterns'])}")
					if data.get("quality_issues"):
						st.write(f"**Quality Issues:** {', '.join(data['quality_issues'])}")
				else:
					st.success("Response Generated")
					st.write(data["response"])
					st.write(f"**Severity:** {data['severity']}")
					st.write(f"**Threat Score:** {data['threat_score']}")
					st.write(f"**Quality Score:** {data['quality_score']}")
			else:
				st.error(f"Request failed: {error_detail(response)}")
	else:
		st.error("Access Denied: No valid role assigned")

	if st.sidebar.button("Logout"):
		logout()