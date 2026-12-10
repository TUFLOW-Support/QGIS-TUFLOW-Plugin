# tuflow_viewer_v2 – Refactoring Plan & Progress

Status legend: ⬜ not started · 🔄 in progress · ✅ done

## Progress tracker

| # | Step | Status | Notes |
|---|------|--------|-------|
| 1 | Remove `SupportUI`/`Supports*` protocols | ✅ | Used `self: 'TVPlotWidget'` instead of the TYPE_CHECKING-base trick (see change log) |
| 2 | Unify imports, delete `TestCase` import branches | ✅ | Absolute `tuflow.…` for anything outside the package; see change log |
| 3 | Extract selection → plot-items resolver; add enums | ✅ | |
| 4 | Convert mixins to composed collaborators | ✅ | `PlotLinker`, `SelectionTool`, `DrawController`, `MapFeedback`, `QgisHooks`, `ContextMenu`, `PlotManager`, `PlotExporter`, `SecondaryAxis` done; all widget-level mixins removed; per-plot-type helpers are now `plot_data/*PlotData` strategies |
| 5 | Split `TuflowViewer` god-object | ✅ | `OutputRegistry`, `TemporalState`, `OutputLoader`, `PlotWindowManager`, `QgisIntegration`; facade kept |
| 6 | Formats: explicit output interface + registry | ✅ (partial) | `LayerType` enum + capability members on `TuflowViewerOutput`; registry/ABC deferred |
| 7 | Narrow fixes (see section 4) | ✅ | all items done |

---

## 1. Big picture

### 1a. Mixin soup in `TVPlotWidget`
- 8–9 mixins (~2,500 lines) share state via `self` (~100 uses of `self.tv/toolbar/_colours/plot_graph`).
- Init/teardown order is implicit; "Depends on X" exists only in docstrings.
- `SupportUI` protocols were added to silence IDE warnings, but they hurt code navigation, are duplicated across 6 files, and have drifted from the real signatures (e.g. `get_result_combinations_for_plotting` is `list` in the protocol, `dict` in the implementation).

**Recommendation:** composition. `DrawTool`, `SelectionTool`, `PlotLinker`, `Interaction`, `ContextMenu`, `QgisHooks`, `PlotManager` become plain classes taking the widget (or narrow dependencies) in their constructor. `TVPlotWidget` owns them and tears them down in reverse order in `close()`.

**Interim step:** keep mixins, drop protocols, and give the IDE the real base only at type-check time:
```python
if typing.TYPE_CHECKING:
    _Base = TVPlotWidget
else:
    _Base = object

class DrawToolMixin(_Base): ...
```

### 1b. `TuflowViewer` god-object (~720 lines)
Handles project IO, layer events, output registry, temporal controller, logging and plot windows, and is reached through the `get_viewer_instance()` global (~233 call sites).

**Recommendation:** split into `OutputRegistry`, `PlotWindowManager`, `ProjectState`; inject dependencies. Keep `get_viewer_instance()` only at plugin entry points. Remove its lazy-construct side effect.

### 1c. Test-mode switching in production code
~78 `if not QSettings().value('TUFLOW/TestCase')` import branches and ~37 `from .....` deep relative imports.

**Recommendation:** one import style (absolute `tuflow.…`), delete the branches, set up paths in test conftest. Centralise the `pandas` stub fallback in one `compat.py`.

### 1d. Output formats (`fmts/`)
Mixin-heavy (`map_output_mixin`, `gpkg_mixin`, `mesh_mixin`, `time_series_mixin`, `copy_on_load_mixin`) combined with external `pytuflow` classes; plot code uses `isinstance(output, FMTS)` and `LAYER_TYPE` string checks.

**Recommendation:** explicit `TuflowViewerOutput` ABC, decorator-based format registry, capability methods (e.g. `supports_long_section()`) instead of concrete-type checks.

## 2. Mid-level
- Extract `PlotManagerMixin.items_for_plotting` into a pure, unit-testable resolver (avoid repeated `get_viewer_instance()` in loops; `sel_output` is computed twice).
- Plot-type helper mixins (`time_series_/section_/profile_/curtain_plot_helper_mixin`) → strategy objects.
- `_geom_type` set before `super().__init__()` → class attribute.
- Replace magic strings (`'Timeseries'`, `'Section'`, `'marker'`, `'line'`, `'channel'`, `'node'`, `'drawn'`) with enums.
- Consistent `TYPE_CHECKING` / forward-reference style.

## 3. Step 1 detail – removing protocols
Files: `plot_linker_mixin`, `draw_tool_mixin`, `menu_toolbar_mixin`, `interaction_mixin`, `gui_setup_mixin`, `selection_tool_mixin` (22 `Protocol` classes).
1. Delete all `Supports*` / `SupportUI` classes.
2. Replace `self: SupportUI` with `self`.
3. Add the `TYPE_CHECKING` base trick (or attribute annotations) so IDE resolves members.
4. Fix return-type drift noted above.
5. Run tests; verify go-to-definition on mixin members.

## 4. Narrow fixes
1. `base_plot_widget.py`: docstring says "eight mixins" (there are nine) and describes a setter contract that doesn't match the code.
2. `plot_window` property reads `_plot_window`, which is never initialised in `__init__` → possible `AttributeError`.
3. `leaveEvent` → `on_focus_change(None, None)` relies on `*args, **kwargs`; use an explicit method.
4. Teardown `except Exception: logger.debug(...)` → catch `(TypeError, RuntimeError)` only.
5. Split `tests/test_plots_general.py` (924 lines) and `tests/test_fmts.py` (681 lines); add tests for the extracted resolver.

## 5. Change log
_(append an entry per completed step: date, what changed, why, how verified)_

### 2026-10-13 – Step 1: protocols removed
- **What:** deleted all 22 `Protocol` classes (`SupportUI`, `Supports*`) from `plot_linker`, `draw_tool`, `menu_toolbar`, `interaction`, `gui_setup` and `selection_tool` mixins. Every `self: SupportUI` is now `self: 'TVPlotWidget'` (type-checking-only import from `..base_plot_widget`). Pruned `TYPE_CHECKING` imports that only the protocols used.
- **Why not the `_Base = TVPlotWidget` trick from section 1a:** `TVPlotWidget` inherits the mixins, so a mixin inheriting from it creates a base-class cycle that type checkers reject. Annotating `self` with the concrete class gives the same result with no cycle: attribute access on `self` now resolves to the real definitions, so go-to-definition works. This is a stop-gap that goes away in step 4 (composition).
- **Side effect:** the protocols' drifted signatures (e.g. `list` vs `dict` for `get_result_combinations_for_plotting`) are gone; the real annotations are now the only ones.
- **Verified:** `grep` finds no `Protocol`/`SupportUI`/`Supports*` left in the package. All test files pass (run from the plugin root, one file at a time; avoid `unittest discover`, which hangs on Linux): `python3 -m unittest tuflow_viewer_v2.tests.<file>` for `test_selection_container`, `test_plots_general`, `test_fmts`, `test_format_importer`, `test_profiler`, `test_styling`. Runtime behaviour is unchanged (annotations only; all removed imports were `TYPE_CHECKING`-only).
- **Not yet verified:** that your IDE shows no new warnings. Some attributes that the protocols declared (`_hover_marker`, `_plot_window`, `_clyr`, signals) may not be declared on the real class and might now be flagged; if so, declare them in the owning mixin's `_init_*`/class body.

### 2026-10-13 – Step 2: import unification
- **What:** removed every `if not QSettings().value('TUFLOW/TestCase') … else …` import branch (~78 files across `fmts/`, `widgets/`, root modules). Anything outside `tuflow_viewer_v2` is now imported once, absolutely (`from tuflow.pyqtgraph import …`, `from tuflow.compatibility_routines import …`, `from tuflow.pt.pytuflow … import …`), including the pandas-stub fallbacks and `TYPE_CHECKING` imports that used to climb with `....`/`.....`. Imports *within* `tuflow_viewer_v2` stay relative. Unused `QSettings` imports removed. The two pyuic post-processing scripts (`widgets/ui/convert_plot_window_ui.py`, `convert_options_dialog.py`) now emit the absolute form so regenerated UI files stay consistent.
- **Why:** the plugin is always importable as `tuflow` (see `plugins['tuflow']` in `tvinstance.py`), so the absolute form works in both QGIS and the test runner, and the branches (and their runtime `QSettings` reads at import time) were redundant.
- **Deliberately left:** the two *behavioural* `TUFLOW/TestCase` uses: `tvinstance.get_viewer_instance()` (auto-creates the viewer in tests) and `widgets/tv_plot_toolbar.py` (skips `iface` selection action). Candidates for dependency injection in step 5.
- **Behaviour notes (previously diverging branches):** `plot_manager_mixin` now imports `tuflow.tuflow_viewer_v2.fmts` (was `…fmts.fmts` in the production branch); `tuflow_viewer.py` imports `TPC`/`XMDF` from fmts in the production path too (the old test branch had them, production branch didn't); `quiver.py` and `profile_plot_widget.py` kept `QT_STYLE_NO_BRUSH`/`QT_STYLE_DASHED_PEN` which only the production branch lacked. Worth a manual smoke test in QGIS since production previously used the relative branch.
- **Verified:** no `TestCase` import branches or package-escaping relative imports remain (`grep`); all six test modules pass (same commands as step 1).
- **Known follow-up:** tests still load `tuflow_viewer_v2` both as a top-level package and as `tuflow.tuflow_viewer_v2`, so classes can be imported twice under different names. Worth fixing in the test setup (always import via `tuflow.`).

### 2026-10-13 – Step 3: item resolver and enums
- **What:** new `enums.py` (`PlotType`, `SelectionType`, `Domain`, `FeatureGeometry`; `StrEnum`s so they still equal the raw strings, making partial adoption safe). New `widgets/tv_plot_widget/item_resolver.py` with `PlotItemResolver`, extracted from `PlotManagerMixin.items_for_plotting` (now a thin wrapper). The resolver has no `QgsProject`/viewer-global access; those are injected. `selection.py`, the four plot widgets, `tab_widget`, `plot_window`, `interaction_mixin`, `draw_tool_mixin` and `plot_manager_mixin` use the enums.
- **Deliberately not converted:** `map_tools` `colour_generator('drawn')`, widget `_geom_type` 'marker'/'line', `LAYER_TYPE` strings, tab-text labels, `'curve'`, strings in `fmts/`.
- **Verified:** new `tests/test_item_resolver.py` (9 tests, fakes only). All other test modules pass, one file at a time. Note: test modules must import `tests._utils` before other `tuflow.*` modules (pre-existing `tuflow.gui` ↔ `tuflow.utils` import cycle).
- **Quirks preserved (follow-ups):**
  - `id_ not in items_on_plot` compares a `str` to `PlotSourceItem`s, so it is always true; the map-output feature-selection gate effectively only depends on the flag.
  - The old long-section check used the outer selection's output for the inner selection; kept via an explicit `sel_output`.
  - Warning for mixed layers now compares `lyrid` rather than layer objects (equivalent in practice).
  - `PlotSourceItem.branch` setter overwrites index 4 of the id (the location slot in `create_item_id` format), changing equality. Likely a bug; needs a decision.

### 2026-10-13 – Step 4 (part 1): `PlotLinker` and `SelectionTool` composed
- **What:** `PlotLinkerMixin` and `SelectionToolMixin` deleted. Replaced by plain classes `widgets/tv_plot_widget/plot_linker.py` (`PlotLinker`) and `selection_tool.py` (`SelectionTool`), created in `TVPlotWidget.__init__` as `self.linker` / `self.selection_tool` and torn down via `.teardown()` in `close()` (same relative order as before). They take the widget in the constructor and use only a few widget members (listed in the docstrings).
- **API changes:** `w.is_origin_plot` → `w.linker.is_origin`; `set_linked_plot` → `linker.link_to`; `link_to_origin_plot` → `linker.link_to_origin`; `unlink_plot` → `linker.unlink`; `set_plot_linker_visible` → `linker.set_visible`; `w.plot_linker.active` → `w.linker.enabled` (the `plot_linker` icon widget keeps its name); `is_selection_tool_active()` → `selection_tool.active`; `selection_tool_action` → `selection_tool.action`. Callers in `plot_window`, `tab_widget`, `time_series_plot_widget` updated. `TVPlotWidget.toggle_selection_tool` is kept as a one-line delegate because the tests call it ~16 times.
- **Fix on the way:** `SelectionTool.active` is always initialised (the mixin left `_active` unset when there was no viewer).
- **Verified:** new `tests/test_plot_linker.py` (6 tests, mocks). All other test modules pass, one file at a time. Not exercised by tests: real QGIS map-tool interaction for the selection tool and linking across tabs, so a manual smoke test in QGIS is advised.
- **Next in step 4:** `DrawToolMixin` (needs `_hover_marker`/rubber band from `QgisHooksMixin`), then `MenuToolbar`, `GuiSetup`, `Interaction`, `QgisHooks`, `PlotManager` (these share the most state, so do them in dependency order).

### 2026-10-13 – Step 4 (part 2): `DrawController` composed
- **What:** `DrawToolMixin` deleted; replaced by `widgets/tv_plot_widget/draw_controller.py` (`DrawController`), created as `widget.drawing` after the interaction mixin and torn down before it. `drawing.tool` is the QGIS map tool (formerly `widget.draw_tool`).
- **API changes:** `is_draw_tool_active()` → `drawing.is_active()`; `toggle_draw_tool` → `drawing.toggle`; `draw_tool_updated` → `drawing.on_tool_updated`; `draw_menu_updated` → `drawing.on_menu_updated`; `connect_to_plot_window_drawn_item_signals` → `drawing.connect_to_plot_window`; `set_draw_tool` → `drawing.set_tool`; `copy_drawn_items_action`/`export_drawn_items_action` → `drawing.copy_action`/`export_action`. `TVPlotWidget.draw_tool_updated` and `clear_drawn_items` are kept as one-line delegates (tests use them heavily).
- **Cleanup:** removed the dead `help_text_visible` attribute set on the widget (only the map tools' own attribute is read); the two colour-lookup branches share `_item_colour()`.
- **Verified:** all test modules pass (incl. `test_plots_general`, which exercises drawing). Manual QGIS check advised for the draw menu, copy/export actions and switching tools.
- **Next:** `QgisHooks` (hover marker/rubber band, cursor tracker, layer/time hooks), then `MenuToolbar`, `GuiSetup`, `Interaction`, `PlotManager`.

### 2026-10-13 – Step 4 (part 3): `QgisHooksMixin` split
- **What:** `QgisHooksMixin` deleted. It mixed three concerns, now separated:
  - `MapFeedback` (`widget.map_feedback`, `map_feedback.py`): hover marker, hover rubber band and `CursorTrackerManager`; independent of the widget.
  - `QgisHooks` (`widget.qgis`, `qgis_hooks.py`): tracks the QGIS current layer (`qgis.current_layer`, formerly `_clyr`) and re-emits its selection changes via the widget's `selection_changed` signal (which now lives on `TVPlotWidget`), and connects `temporalRangeChanged` to the widget's `qgis_time_changed()`.
  - Stateless helpers are plain functions in `qgis_hooks.py`: `qgis_current_time`, `qgis_time_range_end`, `get_plot_layer(tv, …)`, `get_feature`, `get_channel_feature(tv, …)`, `get_node_feature(tv, …)`.
- **Kept as an override point:** `TVPlotWidget.qgis_time_changed()` (sets `_time_updated`); the four plot types still extend it with `super()`.
- **API changes:** `_cursor_tracker` → `map_feedback.cursor_tracker`; `update_qgis_static_feedback`/`update_qgis_cursor_tracking` → `map_feedback.update_static_feedback`/`update_cursor_tracking`; `update_hover_*_geometry` → `map_feedback.update_hover_*_geometry`; `on_focus_change` now calls `map_feedback.hide_hover()`.
- **Removed dead code:** `qgis_selected_layers`, `qgis_selected_outputs`, `qgis_layers_removed` (no callers anywhere); `get_feature` lost its unused `type_` argument.
- **Verified:** all 8 test modules pass. Manual QGIS check advised: hover marker/rubber band on the map, cursor tracking, selecting features on a layer, and time slider updates.
- **Next:** `MenuToolbar`, `GuiSetup`, `Interaction`, `PlotManager` (the most entangled; likely worth merging `GuiSetup`/`MenuToolbar` into the widget and extracting `PlotManager` around `items_for_plotting`/`update_plot`).

### Step 4, part 4: `ContextMenu`; `MenuToolbarMixin` and `GuiSetupMixin` removed

- **New:** `widgets/tv_plot_widget/context_menu.py` → `ContextMenu` (`widget.context_menu`) with `add_group`, `add_action`, `create(vb, menu)`, `clear(menu)`.
- **Moved:** `update_draw_menu`/`draw_menu_editable_action` → `DrawController.update_menu`/`editable_action`. `line_draw.py`/`point_draw.py` call `plot_widget.drawing.editable_action()`.
- **Folded into `TVPlotWidget`:** toolbar-forwarding signals, `_setup_gui`, `_connect_toolbar_signals`/`_disconnect_toolbar_signals`, theme/colour helpers, `on_focus_change`, `suppress_tooltip`, `get_top_view_box`. Both mixin files deleted.
- **Kept as delegates/extension points:** `create_context_menu(vb, menu)` (overridden by `PreviewPlotWidget` in `gui/browser/db_preview_widget.py`; `CustomViewBox` calls it), `add_context_menu_group/action`, `toggle_selection_tool`, `draw_tool_updated`, `clear_drawn_items`.
- **Parked on the widget until `PlotManager`:** `get_result_combinations_for_plotting`, `get_current_combinations_on_plot`.
- **Bug caught outside the package:** `PreviewPlotWidget` relies on `create_context_menu`; fixed. `DrawController.teardown` now tolerates `_plot_window is None` (the preview widget has none).
- **Note:** `TVPlotWidget.palette` attribute shadows `QWidget.palette()` (pre-existing, untouched).
- **Verified:** all 8 test modules pass; ad-hoc `PreviewPlotWidget` construct/menu/close check passes.

### Step 4, part 5: `PlotManager`; `PlotManagerMixin` removed

- **New:** `widgets/tv_plot_widget/plot_manager.py` → `PlotManager` (`widget.plot_manager`). Owns `selection` (was `_selection`), `layers_removed`, `create_item_id`, feature/drawn selection helpers, `items_for_plotting`, `remove_items_from_plot`, `items_on_plot`, `item_2_curve`, and `get_result_combinations_for_plotting`/`get_current_combinations_on_plot` (moved from the widget).
- **Stayed on the widget:** `plot_data_types`/`plot_data_types_3d` (subclass override hooks, called by the toolbar), `secondary_vb`, `branch_count`.
- **API changes:** all callers (`DrawController`, `SelectionTool`, interaction mixin, four plot types) now use `widget.plot_manager.<method>`; `add_drawn_item_to_selection`/`remove_drawn_item_from_selection` → `add_drawn_item`/`remove_drawn_item`.
- **Verified:** all 8 test modules pass. Manual QGIS check advised: plotting from selection, drawn items, section/curtain/profile overwrite, layer removal.
- **Remaining for step 4:** `InteractionMixin` (+ per-plot-type helper mixins).

### Step 4, part 6: `InteractionMixin` removed (step 4 complete for the top-level mixins)

- **New:** `widgets/tv_plot_widget/exporter.py` → `PlotExporter` (`widget.exporter`: `copy_menu`, `export_menu`, copy/export data, image and SVG). `widgets/tv_plot_widget/secondary_axis.py` → `SecondaryAxis` (`widget.secondary_axis`: `create`, `remove`, `update_views`, `move_item_to_primary/secondary`, `move_all_to_primary`, colour shifting). `widget.secondary_vb` is now a read-only property returning `secondary_axis.vb`.
- **Folded into `TVPlotWidget`:** hover handling (`_on_hover`, `_on_view_box_hover*`), `selected_curve`, `reset_all_mouse_shapes`, `update_plot`/`_update_plot` hook, `clear_plot_all`, `_current_plot_output`, the `plot_link_toggled`/`drawn_item_geom_changed` signals. `TVPlotWidget` now has no mixin bases besides the Qt/UI classes.
- **API changes:** `copy_plot_*`/`export_plot_*` → `exporter.copy_*`/`export_*`; `_copy_menu`/`_export_menu` → `exporter.copy_menu`/`export_menu`; `ProfilePlotWidget.create_secondary_axis` override → `SECONDARY_AXIS_POS = 'top'` class attribute.
- **Behaviour fix:** `remove_secondary_axis` used `getAxis('right') is not None` (always true), so profile plots (axis at top) unlinked the wrong axis. It now uses the stored position.
- **Remaining:** the five per-plot-type helper mixins (`plot_helper_mixin` etc.) are untouched; decide whether to fold them into the plot classes.
- **Verified:** all 8 test modules pass, plus an ad-hoc check creating/removing the secondary axis and closing `PreviewPlotWidget`/`ProfilePlotWidget`. Manual QGIS check advised: moving curves to the secondary axis, copy/export menus, hover feedback.

### Step 5: `TuflowViewer` split (702 → ~270 lines)

- **New modules:** `output_registry.py` → `OutputRegistry` (`viewer.registry`: outputs, handlers, driver/output/layer lookups); `temporal_state.py` → `TemporalState` (`viewer.temporal`); `output_loader.py` → `OutputLoader` (`viewer.loader`: load, layers added/removed, read/save project, reload); `plot_window_manager.py` → `PlotWindowManager` (`viewer.plot_windows`); `qgis_integration.py` → `QgisIntegration` (`viewer.integration`: drop handler, browser provider/filter, context menu).
- **Facade kept:** `TuflowViewer` still exposes `output()`, `outputs()`, `load_output()`, `map_layer_to_output()`, `result_names()`, `data_types()`, `plot_widget()`, `start_time`/`end_time`/`timestep`, `_outputs`, `output_handlers`, `_plot_windows` etc. by delegation, so the ~233 `get_viewer_instance()` call sites are unchanged. Qt signals (`outputs_changed`, `outputs_removed`) stay on the viewer; the loader receives their `emit` as callbacks.
- **Bug fixed:** `_on_layers_will_be_removed` had `except Exception:` then used `e` (NameError). Now `except Exception as e`.
- **Tests:** `tests/test_viewer_collaborators.py` (6 tests, no QGIS project needed).
- **Verified:** all 9 test modules pass. Manual QGIS check advised: load/remove results (incl. duplicated layers, NetCDF grid), save/reopen project, plot window open/close, toolbar button, plugin unload/reload.
- **Not done (deliberate):** `get_viewer_instance()` global and its `TUFLOW/TestCase` auto-create side effect remain; removing them means touching ~233 call sites and is better done incrementally, passing `viewer`/`registry` into constructors.

### Step 6: Format capabilities (partial)

- **Added:** `LayerType` StrEnum (`enums.py`); `TuflowViewerOutput.is_surface` and `SUPPORTS_NODE_LONG_SECTION` (True on `FMTS`).
- **Replaced:** 9 `LAYER_TYPE == 'Surface'` checks in plot mixins/widgets/curve and the `isinstance(output, FMTS)` in `item_resolver.py` (removes the plot-layer import of a concrete format).
- **Deliberately deferred:** decorator registry and ABC. The filesystem scan works, is tested (`test_format_importer`), and is also used by settings; replacing it is risky for little gain. Remaining string checks: `DRIVER_NAME == ...` (tvdrop_handler, output_loader, catch hooks), `selection.py` `LAYER_TYPE` chain (could become per-format `domain_for_feature`).
- **Verified:** all 9 test modules pass. Not run in QGIS.

### Step 7: Narrow fixes (partial)

- Items 1–2 were already resolved by earlier steps (docstring rewritten; `_plot_window = None` set in `_setup_gui`).
- Item 3: `on_focus_change(old=None, new=None)` is explicit; `leaveEvent` calls it without args.
- Item 4: teardown `disconnect` handlers in the widget collaborators now catch `(TypeError, RuntimeError)` only.
- Deferred: splitting the large test files, double-import in tests, `palette` shadowing, `get_viewer_instance()`/`TUFLOW/TestCase` auto-create, per-plot-type mixins → strategies.
- Verified: plots_general, fmts, selection_container, plot_linker pass.

### Step 7b: test clean-up

- **Double import fixed:** all tests now use absolute `tuflow.tuflow_viewer_v2...` imports (no more `from ..x`/`from .x`), so classes are no longer loaded under two module names.
- **`TUFLOW/TestCase` removed from production code:** `tvinstance.get_viewer_instance()` only auto-creates the viewer when `UseNewTuflowViewer` is set; `PlotToolbar` always connects to `iface.actionSelect()`. Tests create the viewer via `tests/_utils.ensure_viewer_instance()` (called from `TuflowViewerTestCase.setUp`).
- **Large test files split:** `test_plots_general` (25 tests) → `test_plots_{time_series,section,profile_curtain,tables_and_cross_sections}`; `test_fmts` (24) → `test_fmts_{map_outputs,time_series,tables_and_cross_sections}`. Test counts preserved. Each keeps the full original import header (unused imports not pruned; no pyflakes available).
- **Verified:** all test modules pass individually.

### Step 7c: `palette` shadowing

- `TVPlotWidget.palette` (an attribute shadowing `QWidget.palette()`) renamed to `theme_palette`; no other users existed (all other `.palette` uses are `theme.palette`). Tests pass.

### Step 7d: per-plot-type mixins → `PlotData` strategies (step 4 complete)

- `widgets/tv_plot_widget/mixins/` → `plot_data/`: `base.py` (`PlotData`, `plot_tooltip()`, `split_depth_averaging()`), `time_series.py`, `section.py`, `profile.py`, `curtain.py` (`*PlotData`, `populate()`). Widgets own one as `widget.plot_data`; no plot widget has mixin bases any more (`PreviewPlotWidget` in `gui/browser` and `fmts.py` updated to use `plot_tooltip`).
- `CurtainPlotData` takes the widget, exposes `vector_cache`/`vert_vel_cache`/`line_to_wkt`/`create_vector_painter`, and now disconnects its `rendererChanged` connections in `teardown()` (previously leaked).
- Removed dead `self.xaxis_units = ''` in the section helper (it set an attribute on the widget that nothing read).
- Verified: all test modules pass individually. `PreviewPlotWidget` only compile-checked (needs QGIS).

### Selection review and fixes (bugs 1–2)

Review findings (not yet addressed unless noted): `Selection` is eight parallel dicts kept in sync by hand; string ids (`TUFLOW-VIEWER::id::lyr-fid`, `curve/out/domain/dtype/loc/n`) are parsed back with `split`; `Selection.__init__` calls the global viewer and runs the `LAYER_TYPE` chain deciding feature ids (belongs on each format); `geom_extract` keeps only the first multipart part; `f['Type']` assumes a non-NULL string; unknown geometry type raises `KeyError`; a layer removed before plotting makes its feature plot against every output; mutation (`layers_removed`) mixed with replacement (`+`); three "active" flags in `SelectionTool`; `SelectionItem` should be a frozen dataclass.

Fixed now:
- `Selection.pop()` left stale `lyr`/`is_tv_layer` entries; now removes all per-id data.
- `Selection.__add__` produced duplicate ids (hence the `while id_ in ids` workaround, removed) and, for a `SelectionItem`, silently dropped the existing selection.
- `PlotManager.remove_drawn_item` removed by colour, so same-coloured drawn items removed the wrong one; it now tracks selection ids per map item (colour kept as a fallback for unknown items).
- Tests: 4 new in `test_selection_container.py` (dict sync, duplicate adds, add item, same-colour drawn removal).

### Selection redesign

- `selection.py` rewritten: `SelectionItem` is a frozen dataclass with a `location` field (`plot_location`), so the resolver no longer parses `TUFLOW-VIEWER::loc::lyr-fid` ids. `Selection` is an ordered dict of items (unique by id) instead of eight parallel dicts; new `add()` (in place), `remove()` (all matching), `__len__`; `get`/`pop`/`+`/iteration/`geom_extract` keep their behaviour. `DrawnSelection` builds a single item.
- The `LAYER_TYPE` if-chain is now the `FEATURE_LOCATIONS` table of small functions; NULL/missing `Type` no longer crashes; layers with unsupported geometry produce no items instead of raising `KeyError`.
- `PlotManager` mutates its selection in place (no more replace-by-`+` / `while pop()` loops).
- Still open: per-format hook instead of the table (needs the test fakes in `test_selection_container` updated), multipart geometries keep only the first part, `SelectionTool` active-flag duplication, stale-layer ownership lookup in the resolver, structured `create_item_id`.
- Tests: `test_selection_container` 18 tests; all other modules pass individually.

### SelectionTool single source of truth
- `SelectionTool.active` is now a property reading the toolbar's `selection_active()`; the duplicate flag is gone.
- A private `_started` flag ensures this plot holds at most one reference on the shared `SelectionMapTool`.
- `SelectionMapTool.finish()` no longer underflows `stack`; Esc stops the tool completely and notifies every plot via `finished`.
- Still open: per-format selection hook, stale-layer lookup in resolver, structured `create_item_id`, multipart geometry.

### Resolver output ownership (stale layers)
- `SelectionItem.output_id` records the owning output at selection time; the resolver now takes `output_by_id` (`get_viewer_instance().output`) instead of a layer lookup.
- A viewer-layer selection whose output has since been removed is skipped, instead of plotting against every output.
- Test added; `PlotManager._output_for_lyrid` removed.
- Still open: per-format selection hook, structured `create_item_id`, multipart geometry.

### Per-format selection hook
- `TuflowViewerOutput.selection_location(feature, layer_name)` returns `(location, domain, chan_type)`, or `None` for map outputs.
- Overrides: `TimeSeriesMixin` (plot layers), `TuflowCrossSections`/`DATCrossSections` (shared `fmts/xs_location.py`), `BCTablesCheck`, `HydTablesCheck`, `FVBCTide`.
- `selection.py` no longer has the `FEATURE_LOCATIONS` table or knows about layer types; test fakes now subclass real format classes.
- Still open: structured `create_item_id`, multipart geometry.

### Structured plot item keys
- New `PlotItemKey` (frozen dataclass: plot type, output, domain, data type, location tuple, `sub_id`, `suffix`). `str(key)` gives the old `a/b/c/d/loc/n` format with `%`, `/` and `&` escaped per component, so locations can't be confused with separators.
- `PlotSourceItem` takes a `key`; `id` is now a read-only property. Equality/`fuzzy_match` use key fields instead of splitting strings; `is_vector` replaces `id.endswith('.vector')`.
- Bug fixed: the `branch` setter used to overwrite the *location* slot of the id (so different locations on the same branch collided); it now sets `sub_id`.
- `PlotManager.create_item_id` and the resolver's injected `create_item_id` are gone; the resolver builds keys directly. `PreviewPlotWidget` updated (compile-checked only).
- Still open: multipart geometry.

### Test additions (safety net before further changes)
- `test_selection_tools` (SelectionTool + SelectionMapTool ref-counting/Esc), `test_plot_manager_drawn` (remove-by-identity), `test_output_loader` (load/merge/duplicate/remove/unload), `test_draw_controller` (toggle, updates, removal, teardown).
- Still untested: `PlotWindowManager`, `QgisIntegration`, `PlotExporter`, `MapFeedback`, `QgisHooks`, `PlotManager.items_for_plotting` end to end, `PreviewPlotWidget`, multipart geometry.

### Test additions, part 2
- `test_widget_collaborators` (MapFeedback, QgisHooks, PlotExporter), `test_window_and_integration` (PlotWindowManager, QgisIntegration), `test_plot_manager_items` (resolver wired through PlotManager), `test_preview_plot_widget`.
- Still untested: multipart geometry (deferred), `plot_data` strategies beyond plot-level tests.

### Narrowed exception handling

`except Exception` went from 65 to 20 sites in production code.
- Teardown/disconnect sites now catch `(TypeError, RuntimeError)`; scene removal, `removeAction` and window close catch `RuntimeError`; file-lock probes catch `OSError`.
- Remaining 20 are deliberate boundaries (file-format probes, UI event handlers, drop/load handlers). These now log with `exc_info=True`.
- All 23 test modules pass.

### Removed `get_viewer_instance()` from the data layer

- `PlotSourceItem` takes `output` as an argument (the resolver passes the output it already has); no global lookup.
- `Selection(lyr, feats, output_by_id)` takes its output lookup; `PlotManager` passes `widget.tv.output`.
- `PlotManager`, `plot_data/curtain.py` and the time series/section/curtain/profile/base plot widgets use `self.tv` / `widget.tv`.
- Still using the global (deliberately): icon/theme/help-text lookups in UI widgets and map tools, browser/drop/context-menu entry points, `TVPlotWidget.__init__` (the single place `tv` is obtained).
- Tests no longer patch the global for items/resolver/manager.

### Explicit viewer creation
- `get_viewer_instance()` is a pure getter; it no longer creates a viewer. `create_viewer(iface, insert_before_action)` in `tvinstance.py` builds one and registers it on the plugin.
- `tuflowqgis_menu.load_tuflow_viewer_v2` and the test helper `ensure_viewer_instance()` use `create_viewer`. The `viewer_initialising` class flag is gone.
- Related fixes: `initGui` no longer loads the viewer twice (the dropped duplicate was being unloaded by `__del__`); `__del__` removed, `unload()` and `PlotWindow.reject()` / `BasePlotWidget.close()` are idempotent; draw controller disconnects are guarded.

### Drawing-tool and colour teardown fixes
- `DrawController.teardown` ignores plot widgets already `_closed`, so closing a window with several time series plots clears the drawing tool.
- `teardown` also disconnects from the plot window's `markersChanged`/`linesChanged` (a replaced widget's controller used to hit a deleted `DrawnItemMenu`), and releases drawn-item colours when it is the last plot of that geometry type.
- `PlotManager.release_plot_colours()` is called from `BasePlotWidget.close()` so selection colours are returned on close/plot-type switch.

### Removed `get_viewer_instance()` from `fmts/`
- New `output_services.py`: `OutputServices` (settings, registry, temporal; `outputs()`, `map_layer_to_output()`, `configure_temporal_controller()`) and the `OutputServicesUser` base, which `TuflowViewerOutput`, `CopyOnLoadMixin` and `CATCHQgisHooks` inherit as `self.services`.
- `TuflowViewer.__init__` binds the services (outputs are built in many places with format-specific constructors, so constructor injection was impractical); `unload()` unbinds them.
- 31 of 32 uses replaced. The remaining one is `update_plot_windows_with_new_name` in `tvoutput.py`, which updates plot window UI (a signal would be the cleaner fix).

### Output rename via signal
- `TuflowViewerOutput.name_changed` calls `services.output_renamed(self)` (wired to the new `TuflowViewer.output_renamed` signal) instead of reaching into the viewer's plot windows. `TVPlotToolbar.output_renamed` refreshes its result-name menu (and `active_result_names`). No `get_viewer_instance()` remains in `fmts/`.

### Removed the `TuflowViewer` facade delegates
- Deleted the ~20 pass-through methods/properties (`output`, `outputs`, `data_types`, `result_names`, `map_layer_to_output`, `load_output`, `reload_layer`, `get_driver_from_*`, `output_handlers`, `_outputs`, `_plot_windows`, `plot_widget`, temporal shortcuts).
- Callers now use the collaborators: `tv.registry.*`, `tv.loader.*`, `tv.temporal.*`, `tv.plot_windows.*`. `TuflowViewer` keeps only construction, `unload`, theme/icons, and its signals.
- ~50 call sites (plugin menu, browser, drop/context handlers, plot widgets, tests) updated mechanically. All test modules pass.

### Explicit collaborator dependencies in `TVPlotWidget`
- `SecondaryAxis(widget, context_menu)`, `PlotExporter(widget, context_menu)` and `DrawController(widget, exporter)` now take the collaborators they register with instead of reading `widget.context_menu`/`widget.exporter`, so a wrong creation order fails at construction.
- All collaborator creation now sits in `TVPlotWidget.__init__` (secondary axis and exporter moved out of `_init_plot_interaction`, with the same effective order). Tests updated; all modules pass.

### De-duplicated overwrite matching (section/curtain/profile)
- New `widgets/tv_plot_widget/overwrite_matcher.py::find_overwrite_index` replaces three near-identical copies of the "which existing curve does this new item overwrite" logic. Plot-specific rules are parameters: `match_exact`/`match_geom`, `skip` (pipes/pits for section, vectors for curtain), `retain_colour_by_geom`, `branch_aware` (section). Pure function, covered by `test_overwrite_matcher` (14 tests).
- Fixed two latent bugs found while merging: the curtain copy referenced an undefined `colours_retained` (NameError whenever no exact or fuzzy match was found), and the section/curtain colour-retaining fallback built indices into a filtered list but used them on the unfiltered one (could overwrite the wrong curve).

### Housekeeping: `plotting` package
- `item_resolver.py`, `plot_item_key.py` and `plotsourceitem.py` moved from `widgets/tv_plot_widget/` to a new widget-free `tuflow_viewer_v2/plotting/` package. `fmts/` and `gui/browser` no longer import from the widgets package for these; ~35 imports updated.
- Deleted the empty `mixins/` directory.
- Left as is (optional): a format decorator registry, and the remaining 20 boundary `except Exception` sites (need the pytuflow reader exception types first).

## Features

### Plot legend (context menu)
`widgets/tv_plot_widget/legend.py::PlotLegend` is a new `TVPlotWidget` collaborator (`widget.legend`). It adds a checkable "Show legend" action to the right-click menu. When on, a pyqtgraph `LegendItem` (top right of the view box, boxed using the theme palette: `base` background, `text` border and labels) is rebuilt from the visible, named curves at the end of every `update_plot()`. It is torn down in `close()`. A "Legend columns" spin box (below "Legend border", not on curtain plots) sets the number of columns the entries are laid out in. Tests: `tests/test_plot_legend.py`.

The legend is parented to the `plotItem` (z 1e6) rather than the view box: the view box is stacked at z -100, behind the axes that draw the grid, so grid lines showed through the legend background. It is re-anchored to the view box's top right on `vb.sigResized`.

Legend text is built by `PlotLegend.curve_text` rather than from the curve's reader-specific label: `<id> - <result type>`, prefixed with `<result name> - ` when more than one result is plotted. Drawn items use `Item N` (matching the draw menu, via `DrawController.drawn_item_number`, matched on colour); selected features use the curve's `loc`. Falls back to the curve name if nothing else is available.

### Font size options
Two spin boxes in the plot context menu (`widgets/spinbox_action.py::SpinBoxAction`, a `QWidgetAction`): "Legend font size" (`PlotLegend`, only shown while the legend is on) and "Axis font size" (new collaborator `widgets/tv_plot_widget/axis_style.py::AxisStyle`, `widget.axis_style`). The axis size sets the tick font and the axis label font on every axis, and is re-applied when the secondary axis is created. Tests: `test_axis_style.py`, `test_plot_legend.py`.

### Axis names
`widgets/tv_plot_widget/axis_names.py` holds the short name/unit tables and `AxisLabelBuilder`; `axis_labels.py::AxisLabels` (`widget.axis_labels`) sets the primary and secondary axis labels from the plotted curves. Units are shown only when consistent across all result types. Labels refresh on `update_plot()`, secondary-axis moves and datetime toggling.

### Curtain legend colour bar
On a curtain plot `PlotLegend.refresh()` shows one colour bar (`pyqtgraph_subclass/colour_bar.py::ColourBarSample`) for the first `PolyCollection` found, instead of per-curve entries. `PolygonItemSample` (pipes) moved to `pyqtgraph_subclass/polygon.py` so both samples share the legend's `sampleType`.
The bar title is the short name and units (e.g. `V (m/s)`), and curtain plots get a "Horizontal colour bar" context menu action (`PlotLegend.orientation_action`).

### Axis padding
`widgets/tv_plot_widget/axis_padding.py::AxisPadding` (`widget.axis_padding`) adds an "Axis padding" submenu (left/right/top/bottom spinboxes, 0 px by default) below "Axis font size". It sets the margins of the plot item's layout, so the legend (parented to the plot item) can be moved off the plot.

### Configure dialog
`widgets/tv_plot_widget/configure.py::PlotConfigure` (`widget.configure`) adds a "Configure..." action (`settings.svg` icon) directly below the default "Plot Options" entry of every plot's context menu (`ContextMenu.add_action_after`). It opens `configure_dialog.py::ConfigureDialog`, modelled on matplotlib's "Figure options": an **Axes** tab (label per visible axis) and a **Curves** tab (pick a curve, then edit its legend label, line style, width and colour; pipes also get a fill colour and pits get marker, size, fill and outline). Lines also have a checkable "Show points" group (off by default) with marker, size, fill and outline: `HoverableCurveItem.set_markers()` lazily creates a child `ScatterPlotItem` that follows the line's data, and `PolygonItemSample` draws the marker in the legend. Each tab has a Reset button that goes back to the automatic label and, for curves, the original style (captured in `TuflowViewerCurve.default_style` the first time a curve is read). OK/Apply/Cancel.
Overrides survive plot refreshes: axis text lives in `AxisLabels.overrides` (blank restores the generated label, see `AxisLabels.auto_labels`) and legend text in `TuflowViewerCurve.custom_label` (used by `PlotLegend.curve_text`). Curtain plots list no curves: the colour bar is the legend and its style comes from QGIS. Tests: `tests/test_configure_dialog.py`.

### Section DEM
`widgets/tv_plot_widget/section_dem.py::SectionDem` (`widget.dem`) adds an "Add DEM to 1D long plot..." action after "Customise..." on section plots, only shown when a loaded TPC/GPKG1D/FMTS result has 1D nodes. `DemDialog` lists the project's raster layers (multi-select) with a Line/Fill option per DEM. Profiles come from `pytuflow.Grid.section()` along the geometry of each visible 1D long plot curve; nothing is drawn until one exists, and it refreshes when curves change. Items are `DemCurveItem`s (not `TuflowViewerCurve`, so the plot manager ignores them), brown by default (shades for several DEMs), and are editable in the Customise dialog and legend. Limitations: DEM and 1D layer CRS are assumed equal; only the first branch's item is in the legend/customise list. Tests: `tests/test_section_dem.py`.

### Pits as vertical lines
Section plots draw pits as grey vertical lines (`pit_curve_item.py::PitCurveItem`, a `HoverableCurveItem`) from the pipe invert to the pit level. `SectionPlotData` asks pytuflow for `['bed level', 'pits']` so the pit rows carry the invert.  The line width is in pixels. A "Display pits as points" action (`SectionPlotWidget.pits_action`, listed below "Add DEM...", only shown when a 1D result is loaded) switches back to the old markers via `_replot_pits()`. Tests: `tests/test_plots_section.py`.

### Use 1D long plot geometry
`SectionPlotWidget.long_geom_action` ("Use 1D long plot geometry") is in the toolbar's selection menu above "Clear", visible only when a 1D result is loaded (`SectionDem.available()`). When checked, map output items (`output.is_surface`, e.g. XMDF) are extracted last and use the geometry of the first visible 1D long plot (`SectionDem.geometries()`) instead of the selected feature's own geometry; toggling re-extracts in place. It does not need "Extract from map outputs" (`extract_from_map_outputs()`), and falls back to the feature geometry when no 1D long plot is on the plot. Only the first long plot's geometry is used.

### Load and cache results
Layer panel right-click > TUFLOW Viewer > "Load and cache results..." (`tvctx_handler.py::load_and_cache_results`) is shown for mesh/raster layers whose output supports `load_into_memory` (XMDF, NCMesh, NCGrid; not the v1.0 QGIS driver). `widgets/load_cache_dialog.py::LoadCacheDialog` lists the temporal data types (maximums excluded) with checkboxes, and shows an orange warning when the backend (`cache_backend()`: `NetCDF4`, `h5py` or `QGIS`) isn't NetCDF4. The load runs on the UI thread with a wait cursor; failures go to the message bar. Types already loaded are recorded on the output (`mark_cached`) and shown greyed out as "<name> (already cached)". Tests: `tests/test_load_cache.py`.

### Export animation
Plot context menu > Export... > "Export animation..." (`PlotExporter.export_animation` -> `animation/plot_animation.py::export_plot_animation`) steps the QGIS temporal controller through the chosen frames and renders the plot widget at each one. `AnimationDialog` has an output folder and output name (images use a pattern such as `####.png`, where `#` is the zero padded frame number and at least 2 are required; switching to a movie clears the default name, switching back adds `_####`), start/end time (frames come from `TemporalControllerWidget.frame_times()`, shown via `display_times()` which removes the small timestep reduction `TemporalState` applies for QGIS), images or movie (FFmpeg), and fps. The FFmpeg options (`animation/ffmpeg_widget.py::FFmpegOptionsWidget`: on PATH or a chosen binary) are enabled for movies and stored globally with `QSettings` via `animation/ffmpeg_settings.py::FFmpegSettings`, so other animation exports can share them. On Windows a "Download FFmpeg" button downloads it (reusing `DownloadBinPackage`) to `~/.tuflow_plugin/tuflow_viewer/ffmpeg` and selects it. Movies render PNG frames to a temp folder then run `ffmpeg` (H.264, yuv420p, padded to even size). The temporal controller frame is restored afterwards. Tests: `tests/test_animation.py`.

### Export map animation (dock widget)
Plugins > TUFLOW > TUFLOW Viewer V2 > "Export animation..." (`TuflowViewer.show_map_animation`) opens `animation/map_animation_dock.py::MapAnimationDock`, docked to the right the first time. Tab 1 reuses the plot animation options (`plot_animation.AnimationOptionsWidget`, now shared with `AnimationDialog`; the options are remembered under their own `tuflow_viewer/map_animation/` keys, FFmpeg settings stay global) plus width/height in pixels. Tab 2 is the layout: title, time, legend, scale bar and north arrow (`ItemStyleGroup`), a custom `.qpt` template (the label with ID `time` shows the time; the template keeps its aspect ratio, extent (zoom/pan) and CRS), and tables of plots, graphics and images. The map uses the canvas's visible layers, extent, CRS and background, so the active results/scalars/vectors are the canvas's. Plots are chosen by plot window ID, view and widget and are added as pictures of the plot as it appears (`render_plot_image`) at a corner, at the size of the plot widget. Graphics are the markers/lines drawn by the plot windows (`collect_graphics`), with an optional label. The time label is a date (strftime format) or relative to a chosen reference time (`format_relative`: `%d %H %M %S %f`); these options (`TimeOptionsGroup`) sit above the plots as they apply to templates too, while the label font/position stay in the default layout. Preview has a time to preview (the closest frame). Items saved in a template (`plot_N`, `graphic_N`, `graphic_label_N`, `image_N`) are reused rather than added again: plots and labels stay where the user put them and graphics are replaced keeping their symbol. `animation/map_layout.py::MapLayout` builds the `QgsPrintLayout` once and each frame only updates the time label, the map temporal range and the plot pictures; `MapAnimator` (a `FrameAnimator`, the base class `PlotAnimator` now shares for images/movie export) follows the legacy method: a new print layout per frame, exported with `QgsLayoutExporter.exportToImage` (a template takes its aspect ratio from the height; all map items in a template get the frame's temporal range). Preview opens the first frame's layout in the QGIS layout designer so it can be adjusted and saved as a template. The menu action uses `icons/icon_video.png`. Tests: `tests/test_map_animation.py`.
