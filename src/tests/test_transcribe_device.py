import os
import unittest
from unittest import mock

from speech import transcribe


class DeviceStatusTest(unittest.TestCase):
    def test_default_is_cpu(self) -> None:
        with mock.patch.dict(os.environ, {"FLOWBOT_WHISPER_DEVICE": "cpu"}, clear=False):
            os.environ.pop("FLOWBOT_WHISPER_COMPUTE", None)
            device, compute, note = transcribe.device_status()
        self.assertEqual(device, "cpu")
        self.assertEqual(compute, "int8")
        self.assertEqual(note, "")

    def test_cuda_without_libraries_falls_back_to_cpu(self) -> None:
        with mock.patch.dict(os.environ, {"FLOWBOT_WHISPER_DEVICE": "cuda"}, clear=False), (
            mock.patch.object(transcribe, "_cuda_ready", return_value=False)
        ):
            device, compute, note = transcribe.device_status()
        self.assertEqual(device, "cpu")
        self.assertEqual(compute, "int8")
        self.assertIn("CUDA", note)

    def test_cuda_ready_uses_float16(self) -> None:
        with mock.patch.dict(os.environ, {"FLOWBOT_WHISPER_DEVICE": "cuda"}, clear=False), (
            mock.patch.object(transcribe, "_cuda_ready", return_value=True)
        ):
            device, compute, note = transcribe.device_status()
        self.assertEqual(device, "cuda")
        self.assertEqual(compute, "float16")
        self.assertEqual(note, "")


if __name__ == "__main__":
    unittest.main()
