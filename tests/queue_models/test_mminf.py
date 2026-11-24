import unittest

from bkitevsim.models.queueing import MMInfStation
from tests.queue_models.queue_test_support import run_queue_model_test


class MMInfTest(unittest.TestCase):
    def test_mminf_station(self):
        run_queue_model_test(
            self,
            MMInfStation,
            kendall="M/M/inf",
            arrival_rate=2.0,
            mean_service=1.0,
            servers=float("inf"),
            capacity=float("inf"),
            station_params={},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
