import unittest

from bkitevsim.models.queueing import MMcKStation
from tests.queue_models.queue_test_support import run_queue_model_test


class MMcKTest(unittest.TestCase):
    def test_mmck_station(self):
        run_queue_model_test(
            self,
            MMcKStation,
            kendall="M/M/c/K",
            arrival_rate=2,
            mean_service=1.0,
            servers=2,
            capacity=2,
            station_params={"servers": 2, "capacity": 2},
        )

    def test_mmck_station_with_waiting_room(self):
        run_queue_model_test(
            self,
            MMcKStation,
            kendall="M/M/c/K",
            arrival_rate=1.6,
            mean_service=1.0,
            servers=2,
            capacity=5,
            station_params={"servers": 2, "capacity": 5},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
