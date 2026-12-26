# DocSync change summary

Drafter: template (offline, extractive — not an LLM)
Latency: 38.69 ms

## Changed symbols
- `login_with_supabase(email, password)` (changed, app.py)
- `clear_user_session()` (changed, app.py)
- `require_login()` (changed, app.py)
- `render_user_badge()` (changed, app.py)
- `make_rbac_filter(role)` (changed, app.py)
- `_filter(metadata)` (changed, app.py)
- `rbac_retrieve(vector_store, query, role, k=5, fetch_k=20)` (changed, app.py)
- `split_into_paragraphs(text)` (changed, app.py)
- `classify_department_keywords(text)` (changed, app.py)
- `classify_department_llm(llm, text)` (changed, app.py)
- `classify_department(text, uploader_department, llm=None, use_llm_fallback=False)` (changed, app.py)
- `extract_text_excluding_tables(plumber_page)` (changed, app.py)
- `_is_in_bbox(obj, bbox)` (changed, app.py)
- `_outside_all_tables(obj)` (changed, app.py)
- `page_has_visuals(page)` (changed, app.py)
- `render_page_png(page, dpi=RENDER_DPI)` (changed, app.py)
- `tables_to_markdown(plumber_page)` (changed, app.py)
- `describe_figures(vision_llm, png_bytes, max_retries=4)` (changed, app.py)
- `build_vector_store(cache_key, file_bytes, use_vision, uploader_department, access_level, use_llm_dept_fallback=False)` (changed, app.py)
- `normalize_question(q)` (changed, app.py)
- `format_docs(docs)` (changed, app.py)
- `format_history(messages_key)` (changed, app.py)
- `run_chatbot_ui(messages_key, uploader_label, header, caption, department, allow_exec_tagging=False)` (changed, app.py)
- `render_landing()` (changed, app.py)
- `render_dept_chatbot()` (changed, app.py)

## Doc sections updated / flagged
- none — no doc section mentions a changed symbol
