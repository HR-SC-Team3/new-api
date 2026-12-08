from fastapi import APIRouter, HTTPException, Response, status

from db import get_session_factory
from models import (
    Location as LocationModel,
    Warehouse as WarehouseModel,
)
from routers.common import conflict_on_integrity_error, get_or_404, parse_id
from schema_validations import (
    Location as LocationSchema,
    LocationInput,
)

router = APIRouter(prefix="/api/v1/locations", tags=["locations"])


def check_foreign_keys(session, data):
    if session.get(WarehouseModel, data.warehouse_id) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid warehouse id",
        )


@router.get("", response_model=list[LocationSchema])
def list_locations():
    with get_session_factory()() as session:
        locations = (
            session.query(LocationModel).order_by(LocationModel.id).all()
        )
        return locations


@router.get("/{id}", response_model=LocationSchema)
def get_location(id: str):
    location_id = parse_id(id, "location")
    with get_session_factory()() as session:
        location = get_or_404(session, LocationModel, location_id, "location")
        return location


@router.post(
    "", response_model=LocationSchema, status_code=status.HTTP_201_CREATED
)
def create_location(data: LocationInput, response: Response):
    with get_session_factory()() as session:
        check_foreign_keys(session, data)
        location = LocationModel(**data.model_dump())
        with conflict_on_integrity_error(
            session, "Could not create location because of database constraint"
        ):
            session.add(location)
            session.commit()
            session.refresh(location)
        response.headers["Location"] = f"/api/v1/locations/{location.id}"
        return location


@router.put("/{id}", response_model=LocationSchema)
def update_location(id: str, data: LocationInput):
    location_id = parse_id(id, "location")
    with get_session_factory()() as session:
        location = get_or_404(session, LocationModel, location_id, "location")

        if data.id != location_id:
            raise HTTPException(
                status_code=400,
                detail="The location id in the body must match the URL",
            )

        check_foreign_keys(session, data)
        for field, value in data.model_dump().items():
            setattr(location, field, value)

        with conflict_on_integrity_error(
            session, "Could not update location because of database constraint"
        ):
            session.commit()
            session.refresh(location)
        return location


@router.delete("/{id}", status_code=status.HTTP_200_OK)
def delete_location(id: str):
    location_id = parse_id(id, "location")
    with get_session_factory()() as session:
        location = get_or_404(session, LocationModel, location_id, "location")
        with conflict_on_integrity_error(
            session, "Could not delete location because of database constraint"
        ):
            session.delete(location)
            session.commit()
        return {"detail": "Location deleted successfully"}
