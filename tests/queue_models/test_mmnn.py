import unittest

from bkitevsim.models.queueing import MMnnStation
from tests.queue_models.queue_test_support import run_queue_model_test


class MMnnTest(unittest.TestCase):
    def test_mmnn_station(self):
        run_queue_model_test(
            self,
            MMnnStation,
            kendall="M/M/n/n",
            arrival_rate=2.0,
            mean_service=1.0,
            servers=3,
            capacity=3,
            station_params={"servers": 3},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
