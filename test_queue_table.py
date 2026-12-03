"""Exercise the real table model against the existing queue action regressions.

Run with anywidget installed to include the widget integration checks.
"""
import importlib.util
import shutil
import subprocess
import unittest

import test_queue_editing as edit_cases
import test_queue_additions_torbox as add_cases


HAS_WIDGETS = importlib.util.find_spec('anywidget') is not None


@unittest.skipUnless(shutil.which('node'), 'Node.js is needed for queue interaction checks')
class TableInteractionTests(unittest.TestCase):
    def test_highlighting_and_download_checkboxes_are_independent(self):
        namespace = {}
        add_cases.load_definitions(namespace, '_QUEUE_TABLE_ESM')
        source = namespace['_QUEUE_TABLE_ESM']
        # Run the actual selection/highlight functions and delegated event handlers without
        # requiring a Colab session or loading the downloader's network setup.
        selection = source[source.index('    function commitSelection'):source.index('    function renderRows')]
        harness = r"""
const assert = require('node:assert/strict');
const state = {
  rows: ['a', 'b', 'c', 'd', 'e'].map(id => ({id})),
  selected_ids: ['a', 'b', 'c', 'd', 'e'],
  highlighted_ids: [],
};
let saves = 0;
const model = {get: key => state[key], set: (key, value) => state[key] = value, save_changes() { saves += 1; }};
let anchor = null, checkAnchor = null, active = null, dragState = null, suppressClick = false, autoScrollId = null;
const rowNodes = new Map(state.rows.map(({id}) => [id, {tr: {dataset: {id}, focus() {}}}]));
const scroll = {}, window = {}, selectAll = {};
const body = {contains: node => [...rowNodes.values()].some(entry => entry.tr === node)};
const handlers = new Map();
function listen(node, event, callback) {
  const key = node === body ? `body:${event}` : node === window ? `window:${event}` : 'selectAll';
  handlers.set(key, callback);
}
function updateSelection() {}
""" + selection + r"""
function targetFor(id, isCheckbox = false) {
  const tr = rowNodes.get(id)?.tr || null;
  return {
    closest(selector) {
      if (selector === 'tr[data-id]') return tr;
      if (selector === 'input[type=checkbox]') return isCheckbox && tr ? {} : null;
      return null;
    },
  };
}
function clickRow(id, extra = {}) {
  handlers.get('body:click')({target: targetFor(id, false), ...extra});
}
function clickCheckbox(id, extra = {}) {
  handlers.get('body:click')({target: targetFor(id, true), ...extra});
}
function key(id, keyName, extra = {}) {
  handlers.get('body:keydown')({target: targetFor(id, false), key: keyName, preventDefault() {}, ...extra});
}
function pointerDown(id, extra = {}, isCheckbox = false) {
  handlers.get('body:pointerdown')({button: 0, pointerId: 1, pointerType: 'mouse', target: targetFor(id, isCheckbox), ...extra});
}
function pointerMove(id, extra = {}) {
  handlers.get('window:pointermove')({pointerId: 1, target: targetFor(id, false), ...extra});
}
function pointerUp(extra = {}) {
  handlers.get('window:pointerup')({pointerId: 1, ...extra});
}
function checked(...ids) { assert.deepEqual(state.selected_ids, ids); }
function highlighted(...ids) { assert.deepEqual(state.highlighted_ids, ids); }

// Highlighting rows never changes download checkboxes.
clickRow('b'); highlighted('b'); checked('a', 'b', 'c', 'd', 'e');
clickRow('d'); highlighted('d'); checked('a', 'b', 'c', 'd', 'e');
clickRow('b', {ctrlKey: true}); highlighted('b', 'd'); checked('a', 'b', 'c', 'd', 'e');
clickRow('b', {metaKey: true}); highlighted('d'); checked('a', 'b', 'c', 'd', 'e');
clickRow('d', {shiftKey: true}); highlighted('b', 'c', 'd'); checked('a', 'b', 'c', 'd', 'e');
clickRow('e', {ctrlKey: true, shiftKey: true}); highlighted('b', 'c', 'd', 'e'); checked('a', 'b', 'c', 'd', 'e');
clickRow('missing'); highlighted('b', 'c', 'd', 'e'); checked('a', 'b', 'c', 'd', 'e');

// Mouse drag highlights a contiguous range and only syncs once on release.
saves = 0;
pointerDown('b');
pointerMove('c'); highlighted('b', 'c'); assert.equal(saves, 0);
pointerMove('d'); highlighted('b', 'c', 'd'); assert.equal(saves, 0);
pointerMove('c'); highlighted('b', 'c'); assert.equal(saves, 0);
pointerUp(); highlighted('b', 'c'); assert.equal(saves, 1);
checked('a', 'b', 'c', 'd', 'e');

// Ctrl/Cmd+drag adds another range without clearing existing highlights, and suppresses stray click on start row.
clickRow('a'); highlighted('a');
saves = 0;
pointerDown('d', {ctrlKey: true});
pointerMove('e'); highlighted('a', 'd', 'e'); assert.equal(saves, 0);
pointerMove('d'); highlighted('a', 'd'); assert.equal(saves, 0);
pointerUp(); highlighted('a', 'd'); assert.equal(saves, 1);
clickRow('d', {ctrlKey: true}); highlighted('a', 'd'); // suppressed post-drag click
checked('a', 'b', 'c', 'd', 'e');

// Dragging from a checkbox, touch input, or right-click never triggers highlight drag.
pointerDown('a', {}, true); pointerMove('c'); pointerUp(); highlighted('a', 'd');
pointerDown('a', {pointerType: 'touch'}); pointerMove('c'); pointerUp(); highlighted('a', 'd');
pointerDown('a', {button: 2}); pointerMove('c'); pointerUp(); highlighted('a', 'd');

// Clicking checkboxes never changes row highlights.
clickRow('b'); clickRow('e', {shiftKey: true}); highlighted('b', 'c', 'd', 'e');
clickCheckbox('c'); checked('a', 'b', 'd', 'e'); highlighted('b', 'c', 'd', 'e');
clickCheckbox('a', {shiftKey: true}); checked('d', 'e'); highlighted('b', 'c', 'd', 'e');
clickCheckbox('a'); checked('a', 'd', 'e'); highlighted('b', 'c', 'd', 'e');
clickCheckbox('c', {shiftKey: true}); checked('a', 'b', 'c', 'd', 'e'); highlighted('b', 'c', 'd', 'e');

// Header checkbox only affects download checkboxes.
selectAll.checked = false; handlers.get('selectAll')(); checked(); highlighted('b', 'c', 'd', 'e');
selectAll.checked = true; handlers.get('selectAll')(); checked('a', 'b', 'c', 'd', 'e'); highlighted('b', 'c', 'd', 'e');

// Keyboard: arrows move highlight, Space toggles download checkbox, Ctrl+A / Esc manage highlights.
key('c', 'ArrowDown'); highlighted('d'); checked('a', 'b', 'c', 'd', 'e');
key('d', ' '); checked('a', 'b', 'c', 'e'); highlighted('d');
key('d', ' '); checked('a', 'b', 'c', 'd', 'e'); highlighted('d');
key('d', 'Home'); highlighted('a'); checked('a', 'b', 'c', 'd', 'e');
key('a', 'End', {shiftKey: true}); highlighted('a', 'b', 'c', 'd', 'e'); checked('a', 'b', 'c', 'd', 'e');
key('c', 'Escape'); highlighted(); checked('a', 'b', 'c', 'd', 'e');
anchor = null;
key('b', 'ArrowDown', {shiftKey: true}); highlighted('b', 'c'); checked('a', 'b', 'c', 'd', 'e');
key('c', 'a', {ctrlKey: true}); highlighted('a', 'b', 'c', 'd', 'e'); checked('a', 'b', 'c', 'd', 'e');

// Removed rows are pruned cleanly from both states.
state.rows = state.rows.filter(row => row.id !== 'b');
commitSelection(['b', 'e']); checked('e');
commitHighlight(['b', 'c']); highlighted('c');
"""
        result = subprocess.run([shutil.which('node'), '-e', harness], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def make_table():
    import ipywidgets as widgets
    namespace = dict(widgets=widgets, drive=None)
    add_cases.load_definitions(namespace, '_QUEUE_TABLE_CSS', '_QUEUE_TABLE_ESM', '_create_queue_widget')
    table = namespace['_create_queue_widget']()
    assert hasattr(table, 'set_rows'), 'Expected the table, not the fallback list'
    return table


@unittest.skipUnless(HAS_WIDGETS, 'Install anywidget to test the real queue widget')
class TableEditingTests(edit_cases.QueueEditingTests):
    def setUp(self):
        super().setUp()
        self.ns['queue_list'] = make_table()
        self.addCleanup(self.ns['queue_list'].close)
        self.ns['update_queue_display'](preserve_selection=False)
        self.select(1, 2, 3)

    def test_full_filename_columns_and_sizes_are_not_truncated(self):
        filename = 'A Very Long Show Name ' * 8 + 'S02E01.mkv'
        self.rows[1].filename = filename + ' (123.4 MB)'
        self.ns['update_queue_display']()
        row = self.ns['queue_list'].rows[1]
        self.assertEqual(row['name'], filename)
        self.assertEqual(row['size'], '123.4 MB')
        self.assertEqual(row['source'], 'Direct')
        self.assertTrue(row['destination'])

    def test_widths_and_selected_task_ids_survive_sort_edit_and_removal(self):
        table = self.ns['queue_list']
        widths = [80, 650, 120, 95, 900, 250]
        table.column_widths = widths
        # Check files 0 and 4 for download while highlighting files 1, 2, 3 for editing.
        download_ids = [self.rows[0].id, self.rows[4].id]
        table.selected_ids = download_ids
        highlighted_ids = list(table.highlighted_ids)
        self.ns['queue_sort_alpha']()
        self.assertCountEqual(table.selected_ids, download_ids)
        self.assertCountEqual(table.highlighted_ids, highlighted_ids)
        self.ns['queue_name_input'].value = 'Edited Show'
        self.ns['apply_queue_changes']()
        self.assertCountEqual(table.selected_ids, download_ids)
        self.assertCountEqual(table.highlighted_ids, highlighted_ids)
        self.assertEqual(table.column_widths, widths)
        # Removing the highlighted rows must keep the other checked download files intact.
        self.ns['queue_remove_selected']()
        self.assertEqual(table.highlighted_ids, [])
        self.assertCountEqual(table.selected_ids, download_ids)
        self.assertEqual(table.column_widths, widths)

    def test_highlighting_and_edits_do_not_change_download_selection(self):
        table = self.ns['queue_list']
        # All 5 files start checked for download; highlight only row 1 to Fix Match.
        all_ids = [row.id for row in self.rows]
        self.assertEqual(table.selected_ids, all_ids)
        table.highlighted_ids = [self.rows[1].id]
        self.ns['tmdb_override_input'].value = 'tv:1'
        self.ns['apply_tmdb_override']()
        self.assertEqual(self.rows[1].tmdb_override, self.match)
        self.assertTrue(all(self.rows[i].tmdb_override is None for i in (0, 2, 3, 4)))
        self.assertEqual(table.selected_ids, all_ids)
        self.assertEqual(table.highlighted_ids, [self.rows[1].id])
        # Moving a highlighted row up/down keeps each file's download checkbox attached to that task.
        moved_id = self.rows[1].id
        checked_ids = [self.rows[0].id, self.rows[2].id]
        table.selected_ids = checked_ids
        self.ns['queue_move_up']()
        self.assertEqual(self.ns['pending_queue'][0].id, moved_id)
        self.assertCountEqual(table.selected_ids, checked_ids)
        self.assertEqual(table.highlighted_ids, [moved_id])
        self.ns['queue_move_down']()
        self.assertEqual(self.ns['pending_queue'][1].id, moved_id)
        self.assertCountEqual(table.selected_ids, checked_ids)
        self.assertEqual(table.highlighted_ids, [moved_id])

    def test_start_downloads_only_checked_rows_independent_of_highlights(self):
        from unittest.mock import Mock
        add_cases.load_definitions(self.ns, 'start_from_queue')
        launch = Mock()
        self.ns.update(_live_batch=None, _launch_live_batch=launch)
        table = self.ns['queue_list']
        # Check rows 0 and 4 for download; highlight row 2 for editing.
        table.selected_ids = [self.rows[0].id, self.rows[4].id]
        table.highlighted_ids = [self.rows[2].id]
        self.ns['start_from_queue'](mode='video')
        launch.assert_called_once_with([self.rows[0], self.rows[4]], 'video')

    def test_browser_selection_uses_ids_and_ignores_removed_files(self):
        table = self.ns['queue_list']
        table.selected_ids = [self.rows[4].id, 'removed-task-id']
        table.highlighted_ids = [self.rows[2].id, 'removed-task-id']
        self.assertEqual(self.ns['_selected_queue_indices'](), [4])
        self.assertEqual(self.ns['_highlighted_queue_indices'](), [2])
        table.options = []
        self.assertEqual((table.rows, table.selected_ids, table.highlighted_ids, table.value, table.highlighted),
                         ([], [], [], (), ()))


@unittest.skipUnless(HAS_WIDGETS, 'Install anywidget to test the real queue widget')
class TableAppendTests(add_cases.AppendQueueTests):
    def setUp(self):
        super().setUp()
        self.ns['queue_list'] = make_table()
        self.addCleanup(self.ns['queue_list'].close)
        self.ns['update_queue_display'](preserve_selection=False)
        self.ns['queue_list'].value = (self.ns['queue_list'].options[0],)

    def test_appending_keeps_resized_columns(self):
        widths = [90, 600, 130, 100, 800, 300]
        self.ns['queue_list'].column_widths = widths
        self.ns['queue_list'].highlighted = (self.ns['queue_list'].options[1],)
        self.add([self.task('New File.mkv')])
        self.assertEqual(self.ns['queue_list'].column_widths, widths)
        self.assertEqual(self.ns['_selected_queue_indices'](), [0, 2])
        self.assertEqual(self.ns['_highlighted_queue_indices'](), [1])


if __name__ == '__main__':
    unittest.main()
