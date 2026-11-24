import unittest

from bkitevsim.models.queueing import MMcStation
from tests.queue_models.queue_test_support import run_queue_model_test


class MMcTest(unittest.TestCase):
    def test_mmc_station(self):
        run_queue_model_test(
            self,
            MMcStation,
            kendall="M/M/c",
            arrival_rate=2.0,
            mean_service=1.0,
            servers=3,
            capacity=float("inf"),
            station_params={"servers": 3},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
