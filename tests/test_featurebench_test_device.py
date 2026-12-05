from proworksim.software_featurebench_test_device import device_for_selection


def test_cpu_default_for_repository_and_file_even_when_cuda_is_imported():
    files = {"tests/test_gpu.py": "import torch\ndef test_cpu():\n    assert torch is not None\n"}
    for selection in (
        {"kind": "full"},
        {"kind": "pytest", "targets": ["tests/test_gpu.py"]},
        {"kind": "pytest", "targets": ["tests/test_gpu.py::test_cpu"]},
    ):
        assert device_for_selection(selection, files)["device"] == "cpu"


def test_cuda_requires_complete_node_binding_and_does_not_spill_to_mixed_selection():
    files = {
        "tests/t.py": "@pytest.mark.skipif(not torch.cuda.is_available(), reason='cuda')\nclass TestDevice:\n    def test_math(self): pass\ndef test_cpu(): pass"
    }
    target = "tests/t.py::TestDevice::test_math"
    value = device_for_selection({"kind": "pytest", "targets": [target]}, files)
    assert value["device"] == "cuda" and value["evidence"][0]["target"] == target
    for extra in ("tests/t.py::test_cpu", "tests/t.py::missing"):
        assert (
            device_for_selection({"kind": "pytest", "targets": [target, extra]}, files)["device"]
            == "cpu"
        )
