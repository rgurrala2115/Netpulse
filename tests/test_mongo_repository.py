from datetime import datetime, timezone

import mongomock
import pytest

from app.config import ALERTS_COLLECTION, DEVICES_COLLECTION
from app.db.collections import device_from_document, ensure_indexes
from app.models import AlertResponse, DeviceResponse
from app.repositories.mongo_device_repository import MongoDeviceRepository
from app.services.device_service import DeviceAlreadyExistsError, DeviceService


@pytest.fixture
def database():
	return mongomock.MongoClient(tz_aware=True).netpulse_test


@pytest.fixture
def repository(database):
	ensure_indexes(database)
	return MongoDeviceRepository(database)


@pytest.fixture
def device():
	return DeviceResponse(
		device_id="RTR-901",
		name="Branch Router",
		device_type="router",
		ip_address="192.168.10.1",
		location="Building A",
	)


def test_indexes_are_idempotent_and_enforce_unique_device_ids(database):
	ensure_indexes(database)
	ensure_indexes(database)
	indexes = database[DEVICES_COLLECTION].index_information()
	assert indexes["device_id_1"]["unique"] is True
	assert "device_id_1" in database[ALERTS_COLLECTION].index_information()
	assert "timestamp_1" in database[ALERTS_COLLECTION].index_information()


def test_repository_round_trips_devices_and_strips_mongo_id(repository, device):
	repository.add_device(device)
	stored = repository.get_device(device.device_id)

	assert stored == device
	assert not hasattr(stored, "_id")
	assert repository.list_devices() == [device]


def test_duplicate_device_maps_to_domain_error(repository, device):
	repository.add_device(device)
	with pytest.raises(DeviceAlreadyExistsError):
		repository.add_device(device)


def test_repository_updates_status_and_saves_alert(repository, device):
	repository.add_device(device)
	assert repository.update_status(device.device_id, "offline").status == "offline"
	assert repository.update_status("missing", "offline") is None

	current_time = datetime.now(timezone.utc)
	alert = AlertResponse(
		device_id=device.device_id,
		message="Device went offline",
		timestamp=current_time.replace(
			microsecond=current_time.microsecond // 1000 * 1000
		),
	)
	repository.save_alert(alert)
	assert repository.list_alerts() == [alert]


def test_service_offline_transition_creates_exactly_one_persistent_alert(repository, device):
	service = DeviceService(repository)
	service.register(device)
	service.update_status(device.device_id, "offline")
	service.update_status(device.device_id, "offline")

	assert len(service.list_alerts()) == 1


def test_older_device_document_defaults_location_to_none(device):
	document = {
		"device_id": device.device_id,
		"name": device.name,
		"device_type": device.device_type,
		"ip_address": str(device.ip_address),
		"status": device.status,
	}

	assert device_from_document(document).location is None