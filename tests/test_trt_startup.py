"""GPU-free regression tests for the deployment worker's startup path."""
import sys
import threading
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service import app as service, backends, body, surface_defects


class WorkerStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_tensorrt_probes_overlap_and_all_runners_are_closed(self):
        both_loading = threading.Barrier(2, timeout=2)
        hole, detail, paint = Mock(), Mock(), Mock()
        bundle = service.SurfaceDefectBundle(detail, paint)

        def load_hole(*args):
            both_loading.wait()
            return hole

        def load_surface(*args, **kwargs):
            both_loading.wait()
            return bundle

        with patch.object(service, 'load_backend', load_hole), \
             patch.object(service, 'load_surface_bundle', load_surface):
            app = service.create_app(('tensorrt',), load_runner=load_hole)
            async with app.router.lifespan_context(app):
                status = app.state.statuses['tensorrt']
                self.assertTrue(status['available'], status)
                self.assertEqual(status['surface_defects'], {'paint': True, 'detail': True})
        for runner in (hole, detail, paint):
            runner.close.assert_called_once_with()

    async def test_failed_primary_does_not_leak_parallel_detector(self):
        started = threading.Event()
        detail = Mock()

        def load_hole(*args):
            started.wait(2)
            raise RuntimeError('bad engine')

        def load_surface(*args, **kwargs):
            started.set()
            return service.SurfaceDefectBundle(detail, None)

        with patch.object(service, 'load_backend', load_hole), \
             patch.object(service, 'load_surface_bundle', load_surface):
            app = service.create_app(('tensorrt',), load_runner=load_hole)
            async with app.router.lifespan_context(app):
                self.assertFalse(app.state.statuses['tensorrt']['available'])
                self.assertNotIn('tensorrt', app.state.runners)
        detail.close.assert_called_once_with()

    async def test_cpu_still_probes_the_primary_first(self):
        order = []
        def load_hole(*args):
            order.append('hole')
            return Mock()

        def load_surface(*args, **kwargs):
            order.append('surface')
            return service.SurfaceDefectBundle()

        with patch.object(service, 'load_backend', load_hole), \
             patch.object(service, 'load_surface_bundle', load_surface):
            app = service.create_app(('cpu',), load_runner=load_hole)
            async with app.router.lifespan_context(app):
                self.assertEqual(order, ['hole', 'surface'])
                self.assertEqual(app.state.statuses['cpu']['surface_defects'], {'paint': False, 'detail': False})


class CacheTests(unittest.TestCase):
    def test_2080_ti_uses_all_sm75_engines(self):
        devices = [(0, 'NVIDIA GeForce RTX 2080 Ti', 7, 5)]
        with patch.object(backends, '_probe_cuda_devices', return_value=(13000, devices)):
            for model_dir, default, sm75 in [
                (service.DEFAULT_MODEL_DIR, backends.ENGINE_NAME, backends.ENGINE_NAME_SM75),
                (service.DEFAULT_MODEL_DIR, surface_defects.DETAIL_ENGINE_NAME, surface_defects.DETAIL_ENGINE_NAME_SM75),
                (body.MODEL_DIR, body.ENGINE_NAME, body.ENGINE_NAME_SM75),
            ]:
                path, index, _ = backends.select_tensorrt_engine(model_dir, default, sm75)
                self.assertTrue(path.name.endswith('_sm75.engine'))
                self.assertEqual(index, 0)

    def test_close_persists_late_compilation_only_after_a_successful_probe(self):
        for cls in (backends.RtxRunner, surface_defects.DetectRtxRunner):
            for hit, passed, final in [(False, True, b'compiled'), (True, True, b'compiled'),
                                       (True, True, b'x'), (True, False, b'compiled')]:
                with self.subTest(cls=cls, hit=hit, passed=passed, final=final), TemporaryDirectory() as tmp:
                    cache = backends.RtxRuntimeCache(Path('model_sm75.engine'), b'engine')
                    cache.path = Path(tmp) / cache.path.name
                    if hit:
                        cache.path.write_bytes(b'jit')
                    engine = Mock()
                    native = engine.create_runtime_config.return_value.create_runtime_cache.return_value
                    native.deserialize.return_value = True
                    native.serialize.return_value = b'jit'
                    cache.create_context(engine)
                    if passed:
                        cache.save_after_probe()
                    self.assertEqual(cache.path.read_bytes(), b'jit')
                    native.serialize.return_value = final
                    runner = cls.__new__(cls)
                    runner.current_device = nullcontext
                    runner.runtime_cache = cache
                    runner.resources = runner.cuda = runner.driver = runner.device = Mock()
                    runner.close()
                    self.assertEqual(cache.path.read_bytes(), final if passed and len(final) > 3 else b'jit')


if __name__ == '__main__':
    unittest.main()
