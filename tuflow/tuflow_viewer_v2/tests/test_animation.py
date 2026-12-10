import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest import mock

from tuflow.tuflow_viewer_v2.tests.stubs.qgis_stubs import QGIS  # import so that it's initialised
from tuflow.tuflow_viewer_v2.tests._utils import TuflowViewerTestCase
from tuflow.tuflow_viewer_v2.animation import ffmpeg_settings
from tuflow.tuflow_viewer_v2.animation.ffmpeg_settings import FFmpegSettings, ffmpeg_cache_dir
from tuflow.tuflow_viewer_v2.animation.ffmpeg_widget import FFmpegOptionsWidget
from tuflow.tuflow_viewer_v2.animation import plot_animation
from tuflow.tuflow_viewer_v2.animation.plot_animation import (AnimationDialog, PlotAnimator, ffmpeg_command, image_name,
                                                                    numbered_name, display_times)


class FakeWidget:
    def __init__(self):
        from tuflow.pyqtgraph import PlotWidget
        self.plot_graph = PlotWidget()


class TestAnimation(TuflowViewerTestCase):

    def test_ffmpeg_cache_dir(self):
        self.assertEqual(('.tuflow_plugin', 'tuflow_viewer', 'ffmpeg'), ffmpeg_cache_dir().parts[-3:])

    def test_ffmpeg_settings(self):
        FFmpegSettings(False, '/some/ffmpeg').save()
        s = FFmpegSettings.load()
        self.assertFalse(s.use_path)
        self.assertEqual('/some/ffmpeg', s.custom_path)
        self.assertIsNone(s.binary())  # path does not exist
        with tempfile.NamedTemporaryFile() as f:
            self.assertEqual(f.name, FFmpegSettings(False, f.name).binary())
        w = FFmpegOptionsWidget()
        self.assertTrue(w.custom_radio.isChecked())
        self.assertTrue(w.path_edit.isEnabled())
        w.path_radio.setChecked(True)
        self.assertFalse(w.path_edit.isEnabled())
        w.save()
        self.assertTrue(FFmpegSettings.load().use_path)

    def test_download_button_windows_only(self):
        w = FFmpegOptionsWidget()
        self.assertEqual(ffmpeg_settings.download_available(), w.download_button.isVisibleTo(w))

    def test_dialog_range_and_validation(self):
        t0 = datetime(2020, 1, 1, tzinfo=timezone.utc)
        times = [t0 + timedelta(hours=i) for i in range(5)]
        dlg = AnimationDialog(times)
        self.assertEqual([0, 1, 2, 3, 4], dlg.frame_indices())
        dlg.start_edit.setDateTime(dlg.start_edit.dateTime().addSecs(3600))
        dlg.end_edit.setDateTime(dlg.end_edit.dateTime().addSecs(-3600))
        self.assertEqual([1, 2, 3], dlg.frame_indices())
        dlg.folder_edit.setText('')
        self.assertIn('folder', dlg.validate())
        dlg.folder_edit.setText('/tmp/out')
        dlg.images_radio.setChecked(True)
        self.assertEqual('####.png', dlg.name_edit.text())
        self.assertEqual('', dlg.validate())
        self.assertFalse(dlg.fps_spin.isEnabled())
        dlg.movie_radio.setChecked(True)
        self.assertTrue(dlg.fps_spin.isEnabled())
        self.assertTrue(dlg.ffmpeg_group.isEnabled())
        self.assertEqual('', dlg.name_edit.text())  # the default image name is cleared for movies
        self.assertIn('name', dlg.validate())
        dlg.name_edit.setText('anim')
        self.assertEqual('anim.mp4', dlg.output_name())
        dlg.images_radio.setChecked(True)
        self.assertEqual('anim_####.png', dlg.name_edit.text())
        dlg.name_edit.setText('frame_##.jpg')
        dlg.movie_radio.setChecked(True)
        self.assertEqual('frame_##.mp4', dlg.output_name())

    def test_names(self):
        self.assertEqual('####.png', image_name(''))
        self.assertEqual('a_####.png', image_name('a'))
        self.assertEqual('a_##.jpg', image_name('a_##.jpg'))
        self.assertEqual('a_####.png', image_name('a.mp4'))
        self.assertEqual('x_0007.png', numbered_name('x_####.png', 7))
        self.assertEqual('0003.png', numbered_name('####.png', 3))

    def test_display_times_remove_viewer_offset(self):
        t0 = datetime(1990, 1, 1, tzinfo=timezone.utc)

        class Controller:
            units = 'seconds'
            timestep = 3599.999
            start_time = t0
            def frame_times(self):
                return [t0 + timedelta(seconds=i * 3600) for i in range(4)]

        class State:
            timestep = 3599.999
        times = display_times(Controller(), State())
        self.assertEqual(t0 + timedelta(hours=3), times[-1])
        State.timestep = 1800.  # not the viewer's timestep, so left alone
        self.assertEqual(Controller().frame_times(), display_times(Controller(), State()))

    def test_export_images(self):
        frames_set = []
        animator = PlotAnimator(FakeWidget(), frames_set.append)
        with tempfile.TemporaryDirectory() as d:
            files = animator.export_images([2, 4, 6], Path(d) / 'out', 'f_####.png')
            self.assertEqual(['f_0001.png', 'f_0002.png', 'f_0003.png'], [x.name for x in files])
            self.assertTrue(all(x.stat().st_size > 0 for x in files))
            self.assertEqual([2, 4, 6], frames_set)
            self.assertEqual(1, len(animator.export_images([1, 2], Path(d) / 'cancel', '####.png', lambda i: i < 1)))

    def test_export_movie(self):
        calls = []
        animator = PlotAnimator(FakeWidget(), lambda i: None)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(
                plot_animation, 'run_ffmpeg', side_effect=lambda cmd: calls.append((cmd, len(list(Path(cmd[5]).parent.glob('*.png'))))) or (True, '')):
            ok, _ = animator.export_movie([0, 1, 2], Path(d) / 'sub' / 'a.mp4', 'ffmpeg', 8)
        self.assertTrue(ok)
        self.assertEqual(3, calls[0][1])  # the frames exist when FFmpeg is run
        self.assertEqual('a.mp4', Path(calls[0][0][-1]).name)

    def test_ffmpeg_command(self):
        cmd = ffmpeg_command('ffmpeg', 'f_%05d.png', 'o.mp4', 12)
        self.assertEqual(['ffmpeg', '-y', '-framerate', '12', '-i', 'f_%05d.png'], cmd[:6])
        self.assertEqual('o.mp4', cmd[-1])
