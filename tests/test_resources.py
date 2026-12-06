"""The peak-memory reading used in evaluation reports works on Windows and Linux."""
import sys

import pytest

from tools.resources import peak_working_set_mib

MEASURED = sys.platform == "win32" or sys.platform.startswith("linux")


@pytest.mark.skipif(not MEASURED, reason="measured on Windows and Linux")
def test_the_peak_working_set_of_this_process_is_a_plausible_number_of_mebibytes():
    value = peak_working_set_mib()
    assert value is not None and 10 < value < 64 * 1024
