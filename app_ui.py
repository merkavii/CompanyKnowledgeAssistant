from urllib.parse import quote
import requests
import streamlit as st

# تنظیمات صفحه
st.set_page_config(
    page_title="Company Knowledge Assistant",
    page_icon="🤖",
    layout="wide",
)

API_URL = "http://127.0.0.1:8000"
IMAGE_EXTENSIONS = ("png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif")
SUPPORTED_FILE_TYPES = ["pdf", "txt", *IMAGE_EXTENSIONS]
WRITE_ROLES = {"manager", "devops", "admin"}


def auth_headers() -> dict:
    token = st.session_state.get("auth_token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def ingest_uploaded_file(uploaded_file, allowed_roles: str, replace_existing: bool = False):
    """Upload a document or image to the FastAPI /ingest endpoint."""
    mime_type = uploaded_file.type or "application/octet-stream"
    files = {"file": (uploaded_file.name, uploaded_file.getvalue(), mime_type)}
    data = {
        "allowed_roles": allowed_roles,
        "replace_existing": str(replace_existing).lower(),
    }
    return requests.post(f"{API_URL}/ingest", files=files, data=data, headers=auth_headers())


def is_image_file(filename: str) -> bool:
    return filename.lower().endswith(tuple(f".{ext}" for ext in IMAGE_EXTENSIONS))


def format_citations(res_data: dict) -> str:
    """Format citations with optional page numbers, falling back to plain sources."""
    citations = res_data.get("citations") or []
    if citations:
        labels = []
        for item in citations:
            name = item.get("source_file", "")
            page = item.get("page_number")
            labels.append(f"{name} (ص {page})" if page is not None else name)
        return ", ".join(labels)

    sources = res_data.get("sources") or []
    return ", ".join(sources)


def logout_user() -> None:
    for key in ("auth_token", "auth_user", "auth_roles"):
        st.session_state.pop(key, None)


st.title("🏢 Company Knowledge Assistant")
st.markdown("سامانه هوشمند مدیریت دانش سازمان با قابلیت کنترل دسترسی (RBAC) و استناد به منابع")

is_authenticated = bool(st.session_state.get("auth_token"))
user_roles = st.session_state.get("auth_roles", [])
can_write_docs = any(role in WRITE_ROLES for role in user_roles)

# پنل کناری (Sidebar) برای احراز هویت، آپلود و مدیریت اسناد
with st.sidebar:
    st.header("🔐 حساب کاربری و امنیت (RBAC)")

    if not is_authenticated:
        with st.form("login_form"):
            username = st.text_input("نام کاربری", placeholder="مثلاً manager")
            password = st.text_input("رمز عبور", type="password")
            submitted = st.form_submit_button("ورود به سامانه")
            if submitted:
                try:
                    login_resp = requests.post(
                        f"{API_URL}/auth/login",
                        json={"username": username.strip(), "password": password},
                        timeout=5,
                    )
                    if login_resp.status_code == 200:
                        token_data = login_resp.json()
                        st.session_state["auth_token"] = token_data["access_token"]
                        st.session_state["auth_user"] = token_data["username"]
                        st.session_state["auth_roles"] = token_data["roles"]
                        st.rerun()
                    else:
                        st.error(login_resp.json().get("detail", "نام کاربری یا رمز عبور نادرست است."))
                except Exception as e:
                    st.error(f"خطا در اتصال به سرور FastAPI: {e}")

        with st.expander("حساب‌های نمونه برای تست"):
            st.markdown(
                "- `employee` / `employee123`\n"
                "- `manager` / `manager123`\n"
                "- `devops` / `devops123`\n"
                "- `admin` / `admin123`"
            )
    else:
        st.success(f"کاربر فعال: `{st.session_state['auth_user']}`")
        st.caption(f"نقش‌های تاییدشده: `{', '.join(user_roles)}`")
        if st.button("خروج از حساب"):
            logout_user()
            st.rerun()

    st.divider()
    st.header("📄 مدیریت و آپلود اسناد و تصاویر")

    if not is_authenticated:
        st.info("برای آپلود یا مشاهده اسناد ابتدا وارد حساب کاربری شوید.")
    elif not can_write_docs:
        st.warning("آپلود و حذف اسناد فقط برای نقش‌های `manager`، `devops` و `admin` مجاز است.")
    else:
        uploaded_file = st.file_uploader(
            "آپلود فایل (PDF، TXT یا تصویر)",
            type=SUPPORTED_FILE_TYPES,
        )
        if uploaded_file is not None and is_image_file(uploaded_file.name):
            st.image(uploaded_file, caption=uploaded_file.name, width="stretch")

        allowed_roles_input = st.text_input(
            "نقش‌های مجاز دسترسی (با کاما جدا کنید)",
            value="employee,manager",
            key="allowed_roles_input",
        )
        replace_existing = st.checkbox("جایگزینی در صورت وجود قبلی", value=False)

        if st.button("آپلود و ایندکس در سیستم"):
            if uploaded_file is not None:
                try:
                    with st.spinner("در حال پردازش و برداری‌سازی فایل..."):
                        response = ingest_uploaded_file(
                            uploaded_file,
                            allowed_roles_input,
                            replace_existing=replace_existing,
                        )
                    if response.status_code == 200:
                        res_json = response.json()
                        replaced_note = (
                            f" | جایگزینی {res_json['replaced_chunks']} تکه قبلی"
                            if res_json.get("replaced_chunks")
                            else ""
                        )
                        st.success(
                            f"فایل `{res_json['filename']}` با موفقیت ایندکس شد! "
                            f"({res_json['chunks_created']} تکه{replaced_note})"
                        )
                    elif response.status_code == 409:
                        st.warning(response.json().get("detail", "این فایل قبلاً ایندکس شده است."))
                    elif response.status_code in (401, 403):
                        st.error(response.json().get("detail", "عدم دسترسی مجاز."))
                    else:
                        st.error(f"خطا: {response.json().get('detail', 'خطای ناشناخته')}")
                except Exception as e:
                    st.error(f"خطا در اتصال به سرور FastAPI: {e}")
            else:
                st.warning("لطفاً ابتدا یک فایل انتخاب کنید.")

    if is_authenticated:
        st.divider()
        with st.expander("📚 اسناد قابل دسترس شما", expanded=False):
            try:
                docs_resp = requests.get(
                    f"{API_URL}/documents",
                    headers=auth_headers(),
                    timeout=3,
                )
                if docs_resp.status_code == 200:
                    docs_payload = docs_resp.json()
                    docs = docs_payload.get("documents", [])
                    st.caption(
                        f"مجموع: {docs_payload.get('total_documents', 0)} سند | "
                        f"{docs_payload.get('total_chunks', 0)} تکه"
                    )
                    if not docs:
                        st.info("سندی متناسب با نقش شما یافت نشد.")
                    for doc_info in docs:
                        fname = doc_info["source_file"]
                        roles_text = ", ".join(doc_info.get("allowed_roles", []))
                        pages = doc_info.get("pages") or []
                        pages_text = f" | صفحات: {','.join(map(str, pages))}" if pages else ""
                        col_info, col_del = st.columns([4, 1])
                        with col_info:
                            st.markdown(
                                f"**`{fname}`**\n\n"
                                f"<small>{doc_info['chunk_count']} تکه{pages_text} | نقش‌ها: {roles_text}</small>",
                                unsafe_allow_html=True,
                            )
                        with col_del:
                            if can_write_docs and st.button("🗑️", key=f"del_{fname}", help=f"حذف {fname}"):
                                del_resp = requests.delete(
                                    f"{API_URL}/documents/{quote(fname)}",
                                    headers=auth_headers(),
                                )
                                if del_resp.status_code == 200:
                                    st.rerun()
                                else:
                                    st.error(del_resp.json().get("detail", "خطا در حذف سند"))
                elif docs_resp.status_code == 401:
                    logout_user()
                    st.rerun()
                else:
                    st.warning("امکان دریافت لیست اسناد وجود ندارد.")
            except Exception:
                st.caption("برای مشاهده اسناد، سرور FastAPI باید روشن باشد.")

# بخش اصلی چت
if "messages" not in st.session_state:
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

if not is_authenticated:
    st.info("لطفاً از پنل کناری وارد حساب کاربری خود شوید تا بتوانید سؤال بپرسید.")
else:
    chat_prompt_kwargs = {
        "placeholder": "سؤال خود را بپرسید..."
        if not can_write_docs
        else "سؤال خود را بپرسید یا فایل PDF / تصویر پیوست کنید...",
    }
    if can_write_docs:
        chat_prompt_kwargs["accept_file"] = "multiple"
        chat_prompt_kwargs["file_type"] = SUPPORTED_FILE_TYPES

    if prompt := st.chat_input(**chat_prompt_kwargs):
        if isinstance(prompt, str):
            query = prompt.strip()
            attached_files = []
        else:
            query = (prompt.text or "").strip()
            attached_files = prompt.files or []

        user_display_parts = []
        if attached_files:
            file_names = ", ".join(f"`{f.name}`" for f in attached_files)
            user_display_parts.append(f"📎 فایل‌های پیوست‌شده: {file_names}")
        if query:
            user_display_parts.append(query)
        user_display = "\n\n".join(user_display_parts) or "فایل آپلود شد."

        st.session_state.messages.append({"role": "user", "content": user_display})
        with st.chat_message("user"):
            st.markdown(user_display)
            for attached in attached_files:
                if is_image_file(attached.name):
                    st.image(attached, caption=attached.name, width=280)

        with st.chat_message("assistant"):
            ingest_messages = []
            ingest_succeeded = 0

            if attached_files:
                roles_set = {
                    r.strip()
                    for r in st.session_state.get("allowed_roles_input", "employee,manager").split(",")
                    if r.strip()
                }
                roles_set.update(user_roles)
                effective_roles = ",".join(sorted(roles_set))

                with st.spinner("در حال پردازش و ایندکس فایل‌های پیوست‌شده..."):
                    for attached in attached_files:
                        try:
                            resp = ingest_uploaded_file(attached, effective_roles)
                            if resp.status_code == 200:
                                res_json = resp.json()
                                ingest_succeeded += 1
                                ingest_messages.append(
                                    f"✅ `{res_json['filename']}` پردازش و ذخیره شد "
                                    f"({res_json['chunks_created']} تکه)."
                                )
                            elif resp.status_code == 409:
                                ingest_succeeded += 1
                                detail = resp.json().get("detail", "قبلاً ایندکس شده است.")
                                ingest_messages.append(f"ℹ️ `{attached.name}`: {detail}")
                            else:
                                detail = resp.json().get("detail", "خطای ناشناخته")
                                ingest_messages.append(f"❌ خطا در `{attached.name}`: {detail}")
                        except Exception as e:
                            ingest_messages.append(f"❌ خطا در اتصال برای `{attached.name}`: {e}")

            response_sections = list(ingest_messages)

            if query and (not attached_files or ingest_succeeded > 0):
                with st.spinner("در حال جست‌وجو و تولید پاسخ..."):
                    try:
                        payload = {
                            "query": query,
                            "top_k": 2,
                        }
                        response = requests.post(
                            f"{API_URL}/ask",
                            json=payload,
                            headers=auth_headers(),
                        )
                        if response.status_code == 200:
                            res_data = response.json()
                            answer = res_data.get("answer", "پاسخی یافت نشد.")
                            citations_str = format_citations(res_data)

                            answer_block = answer
                            if citations_str:
                                answer_block += f"\n\n**منابع (Citations):** `{citations_str}`"
                            response_sections.append(answer_block)
                        elif response.status_code == 401:
                            logout_user()
                            response_sections.append("نشست شما منقضی شده است. لطفاً دوباره وارد شوید.")
                        else:
                            err_msg = f"خطا از سرور: {response.json().get('detail', 'خطای داخلی')}"
                            response_sections.append(err_msg)
                    except Exception as e:
                        err_msg = f"اتصال به بک‌اند برقرار نشد: {e}. آیا سرور FastAPI روشن است؟"
                        response_sections.append(err_msg)

            full_response = "\n\n".join(response_sections) if response_sections else "فایلی دریافت نشد."
            st.markdown(full_response)
            st.session_state.messages.append({"role": "assistant", "content": full_response})


# streamlit run app_ui.py
# python -m uvicorn src.api.main:app --reload
