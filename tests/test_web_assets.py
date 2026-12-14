"""页面静态资源与数字输入回归检查（不依赖浏览器）。"""

from __future__ import annotations

import shutil
import subprocess

import pytest

TEMPLATE_LABELS = {
    "default": "通用条目",
    "common": "常用条目",
    "resident": "固定条目",
    "chance": "随机条目",
    "schedule": "日程条目",
    "group": "群聊条目",
    "user": "用户条目",
}


def _read(plugin_dir, *parts):
    return plugin_dir.joinpath(*parts).read_text(encoding="utf-8")


def test_modals_have_no_close_buttons(plugin_dir):
    html = _read(plugin_dir, "web", "index.html")
    assert 'id="i-close"' not in html
    assert 'id="e-close"' not in html
    entries = _read(plugin_dir, "web", "entries.js")
    editor = _read(plugin_dir, "web", "editor.js")
    assert 'D.$("#i-close")' not in entries
    assert 'D.$("#e-close")' not in editor


def test_import_dialog_stays_open_until_a_file_is_chosen(plugin_dir):
    js = _read(plugin_dir, "web", "entries.js")
    pick = js.split('D.$("#i-pick").addEventListener("click", function () {', 1)[1]
    pick = pick.split("});", 1)[0]
    assert "closeImport()" not in pick
    assert 'D.$("#import-file").click();' in pick
    change = js.split('D.$("#import-file").addEventListener("change"', 1)[1]
    assert "importFile(file).then(closeImport, closeImport);" in change


def test_template_labels_match_the_original_plugin(plugin_dir):
    js = _read(plugin_dir, "web", "i18n.js")
    for name, label in TEMPLATE_LABELS.items():
        assert '"template.' + name + '": "' + label + '"' in js
    assert '"template.default": "General"' in js
    assert '"template.common": "Common"' in js


def test_editor_offers_every_template_in_the_original_order(plugin_dir):
    forms = _read(plugin_dir, "web", "forms.js")
    positions = [forms.index(f'id: "{name}"') for name in TEMPLATE_LABELS]
    assert positions == sorted(positions)
    assert "WB_FORMS.order.forEach" in _read(plugin_dir, "web", "editor.js")
    editor = _read(plugin_dir, "web", "editor.js")
    assert "WB_FORMS.order.indexOf(entry.template) >= 0" in editor
    assert 'name !== "default"' not in editor


def test_field_labels_follow_the_original_wording(plugin_dir):
    js = _read(plugin_dir, "web", "i18n.js")
    for label in ("正则触发", "定时触发", "生效概率", "生效时长（秒）", "生效次数"):
        assert label in js


def test_chance_duration_slider_matches_the_original(plugin_dir):
    forms = _read(plugin_dir, "web", "forms.js")
    assert '"chance.duration"' in forms
    assert 'FIELD_META[id + "." + row[0]]' in forms
    assert "slider: { min: 0, max: 600, step: 10 }" in forms


def test_editor_page_has_no_persistent_subtitle(plugin_dir):
    html = _read(plugin_dir, "web", "index.html")
    js = _read(plugin_dir, "web", "i18n.js")
    css = _read(plugin_dir, "web", "app.css")
    assert "page.subtitle" not in html
    assert '"page.subtitle"' not in js
    assert ".page-head .sub" not in css


def test_editor_is_a_fixed_compact_two_column_dialog(plugin_dir):
    css = _read(plugin_dir, "web", "app.css")
    assert "width: min(780px, calc(100vw - 32px));" in css
    assert "height: min(720px, calc(100vh - 40px));" in css
    assert "grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);" in css
    assert "gap: 4px 24px;" in css
    assert "#editor-fields { display: flex; flex-direction: column; gap: 7px; }" in css
    assert ".modal.wide .editor-head { padding: 14px 22px 12px; }" in css
    assert ".modal.wide .modal-scroll { padding-bottom: 12px; }" in css
    assert ".modal.wide .modal-actions { padding: 10px 22px; }" in css


def test_editor_template_picker_lives_in_the_header(plugin_dir):
    html = _read(plugin_dir, "web", "index.html")
    head = html.split('<header class="modal-head editor-head">', 1)[1].split(
        "</header>", 1
    )[0]
    assert 'id="e-template"' in head
    body = html.split('<form class="editor"', 1)[1].split("</form>", 1)[0]
    assert 'id="e-template"' not in body
    assert 'id="editor-fields"' in body


def test_mobile_layout_turns_tables_into_cards(plugin_dir):
    css = _read(plugin_dir, "web", "app.css")
    assert "@media (max-width: 760px)" in css
    assert "#entries-body table.entries tr.entry-row > td.col-triggers" in css
    assert '"pick name state"' in css
    assert '"sid clear"' in css
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in css
    assert ".about-grid { grid-template-columns: 96px minmax(0, 1fr);" in css


def test_mobile_toolbar_and_editor_use_compact_layout(plugin_dir):
    css = _read(plugin_dir, "web", "app.css")
    assert (
        ".stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }" in css
    )
    assert ".filters .field.actions #b-new { flex-basis: 100%; }" in css
    assert ".modal.wide {" in css
    assert "height: calc(100vh - 24px);" in css
    assert "@supports (height: 100dvh)" in css
    assert ".editor .field { grid-template-columns: minmax(0, 1fr); }" in css


def test_embedded_iframe_keeps_dialogs_inside_the_visible_viewport(plugin_dir):
    html = _read(plugin_dir, "web", "index.html")
    assert html.index('src="./viewport.js"') < html.index('src="./app.js"')

    js = _read(plugin_dir, "web", "viewport.js")
    assert "parentWindow.visualViewport" in js
    assert "window.frameElement" in js
    assert '"wb-viewport-clipped"' in js
    assert '"--wb-visible-height"' in js
    assert '"--wb-visible-top"' in js
    assert "view.height + 1 >= view.innerHeight" in js

    css = _read(plugin_dir, "web", "app.css")
    assert "html.wb-viewport-clipped .modal-mask {" in css
    assert "top: var(--wb-visible-top, 0px);" in css
    assert "height: var(--wb-visible-height, 100vh);" in css
    assert "html.wb-viewport-clipped .modal.wide {" in css
    # Overrides must come after the original 100vh and 100dvh rules.
    assert css.index("html.wb-viewport-clipped .modal-mask") > css.index(
        "@supports (height: 100dvh)"
    )


def test_confirm_dialog_is_a_centered_overlay(plugin_dir):
    html = _read(plugin_dir, "web", "index.html")
    theme = _read(plugin_dir, "web", "theme.css")
    assert 'class="modal-mask confirm-mask hidden"' in html
    assert ".confirm-content { display: flex;" in theme
    assert "width: 40px;" in theme
    assert "height: 40px;" in theme


def test_select_all_is_translated(plugin_dir):
    js = _read(plugin_dir, "web", "i18n.js")
    assert '"entries.selectAll": "全选"' in js
    assert '"entries.selectAll": "Select all"' in js
    entries = _read(plugin_dir, "web", "entries.js")
    assert 't("entries.selectAll")' in entries
    assert 'className: "pick-label"' in entries


def test_new_entry_hides_runtime_and_empty_list_placeholders(plugin_dir):
    editor = _read(plugin_dir, "web", "editor.js")
    assert 'box.classList.add("hidden");' in editor
    assert 'box.classList.remove("hidden");' in editor
    assert 'chips.classList.toggle("hidden", !values.length);' in editor
    assert "editor.runtimeNew" not in _read(plugin_dir, "web", "i18n.js")


def test_fixed_template_has_no_priority_field_or_saved_priority(plugin_dir):
    forms = _read(plugin_dir, "web", "forms.js")
    resident = forms.split('id: "resident"', 1)[1].split('id: "chance"', 1)[0]
    assert '["priority"' not in resident
    assert '["name"' in resident and '["content"' in resident
    editor = _read(plugin_dir, "web", "editor.js")
    assert 'current.template === "resident") delete payload.priority;' in editor


def test_unused_fixed_priority_is_marked_in_the_list_and_template_table(plugin_dir):
    entries = _read(plugin_dir, "web", "entries.js")
    about = _read(plugin_dir, "web", "about.js")
    assert 'entry.priority_active === false ? t("common.notApplicable")' in entries
    assert 'name === "resident" ? t("common.notApplicable")' in about
    i18n = _read(plugin_dir, "web", "i18n.js")
    assert '"common.notApplicable": "不适用"' in i18n
    assert '"common.notApplicable": "N/A"' in i18n


def test_numeric_editor_preserves_decimal_drafts_and_saved_values(plugin_dir):
    node = shutil.which("node")
    if node is None:
        pytest.skip("数字输入回归需要 Node.js")
    result = subprocess.run(
        [node, str(plugin_dir / "tests" / "web_editor_numeric.cjs"), str(plugin_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_slider_steps_align_with_entered_values(plugin_dir):
    forms = _read(plugin_dir, "web", "forms.js")
    assert "slider: { min: 0, max: 600, step: 10 }" in forms
    chance = forms.split('"chance.duration"', 1)[1].split("},", 1)[0]
    assert "min: 0" in chance
    assert "slider: { min: 0, max: 1, step: 0.001 }" in forms


def test_escape_only_closes_the_confirm_layer(plugin_dir):
    dom = _read(plugin_dir, "web", "dom.js")
    assert 'if (event.key !== "Escape") return;' in dom
    assert "settleConfirm(false)" in dom
    # 捕获阶段先关确认层并拦住这次按键，避免编辑器跟着关闭
    assert "event.stopPropagation()" in dom
    assert "}, true);" in dom
    editor = _read(plugin_dir, "web", "editor.js")
    guard = editor.split('document.addEventListener("keydown"', 1)[1]
    assert "#confirm-mask" in guard


def test_group_and_user_entries_require_scope_in_the_editor(plugin_dir):
    editor = _read(plugin_dir, "web", "editor.js")
    assert 'current.template === "group"' in editor
    assert 't("editor.validateScope")' in editor
    i18n = _read(plugin_dir, "web", "i18n.js")
    assert '"editor.validateScope": "群聊和用户条目必须填写生效范围。"' in i18n
    assert '"editor.validateScope": "Group and user entries must fill in the scope."' in i18n


def test_selection_checkbox_does_not_open_the_editor(plugin_dir):
    entries = _read(plugin_dir, "web", "entries.js")
    checkbox = entries.split('"aria-label": entry.name', 1)[1].split("});", 1)[0]
    assert "event.stopPropagation()" in checkbox


def test_entry_routes_accept_slashes_in_names(plugin_dir):
    main = _read(plugin_dir, "main.py")
    assert main.count('path="/entries/{name:path}"') == 2
