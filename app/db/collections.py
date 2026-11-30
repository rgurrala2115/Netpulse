"""MongoDB document mappings and idempotent collection index setup."""

from typing import Any

from pymongo import ASCENDING
from pymongo.database import Database

from app.config import ALERTS_COLLECTION, DEVICES_COLLECTION
from app.models import AlertResponse, DeviceResponse


def device_to_document(device: DeviceResponse) -> dict[str, Any]:
	return {
		"device_id": device.device_id,
		"name": device.name,
		"device_type": device.device_type,
		"ip_address": str(device.ip_address),
		"status": device.status,
		"location": device.location,
	}


def device_from_document(document: dict[str, Any]) -> DeviceResponse:
	return DeviceResponse(
		device_id=document["device_id"],
		name=document["name"],
		device_type=document["device_type"],
		ip_address=document["ip_address"],
		status=document["status"],
		location=document.get("location"),
	)


def alert_to_document(alert: AlertResponse) -> dict[str, Any]:
	return {
		"device_id": alert.device_id,
		"message": alert.message,
		"timestamp": alert.timestamp,
	}


def alert_from_document(document: dict[str, Any]) -> AlertResponse:
	return AlertResponse(
		device_id=document["device_id"],
		message=document["message"],
		timestamp=document["timestamp"],
	)


def ensure_indexes(database: Database) -> None:
	database[DEVICES_COLLECTION].create_index(
		[("device_id", ASCENDING)], unique=True
	)
	database[ALERTS_COLLECTION].create_index([("device_id", ASCENDING)])
	database[ALERTS_COLLECTION].create_index([("timestamp", ASCENDING)])