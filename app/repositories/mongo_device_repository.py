"""MongoDB implementation of the DeviceRepository contract."""

from pymongo import ASCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.config import ALERTS_COLLECTION, DEVICES_COLLECTION
from app.db.collections import (
	alert_from_document,
	alert_to_document,
	device_from_document,
	device_to_document,
)
from app.models import AlertResponse, DeviceResponse, DeviceStatus
from app.services.device_service import DeviceAlreadyExistsError


class MongoDeviceRepository:
	def __init__(self, database: Database) -> None:
		self.devices = database[DEVICES_COLLECTION]
		self.alerts = database[ALERTS_COLLECTION]

	def add_device(self, device: DeviceResponse) -> DeviceResponse:
		try:
			self.devices.insert_one(device_to_document(device))
		except DuplicateKeyError as error:
			raise DeviceAlreadyExistsError(device.device_id) from error
		return device.model_copy(deep=True)

	def list_devices(self) -> list[DeviceResponse]:
		return [
			device_from_document(document)
			for document in self.devices.find().sort("device_id", ASCENDING)
		]

	def get_device(self, device_id: str) -> DeviceResponse | None:
		document = self.devices.find_one({"device_id": device_id})
		return device_from_document(document) if document is not None else None

	def update_status(self, device_id: str, status: DeviceStatus) -> DeviceResponse | None:
		result = self.devices.update_one(
			{"device_id": device_id}, {"$set": {"status": status}}
		)
		if result.matched_count == 0:
			return None
		return self.get_device(device_id)

	def save_alert(self, alert: AlertResponse) -> AlertResponse:
		self.alerts.insert_one(alert_to_document(alert))
		return alert.model_copy(deep=True)

	def list_alerts(self) -> list[AlertResponse]:
		documents = self.alerts.find().sort(
			[("timestamp", ASCENDING), ("_id", ASCENDING)]
		)
		return [alert_from_document(document) for document in documents]