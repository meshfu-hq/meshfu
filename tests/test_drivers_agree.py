from meshfu.drivers.contract import check
from meshfu.drivers.demo import DemoDriver


def test_the_demo_driver_takes_the_arguments_the_server_sends():
    check(DemoDriver)          # radio plugins check their own drivers (meshfu-plugins/test_contract.py)
