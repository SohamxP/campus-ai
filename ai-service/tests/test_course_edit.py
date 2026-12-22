from uuid import UUID
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from app.api.courses import CreateCourseRequest, edit

COURSE_ID = UUID("11335577-1234-4567-9876-123456789012")

def test_edit_normalizes_fields_and_passes_owner():
    with patch("app.api.courses.update_course", return_value={"id": str(COURSE_ID)}) as update:
        assert edit(COURSE_ID, CreateCourseRequest(name="  Algorithms  ", code="  CSE 1 "), "owner") == {"id": str(COURSE_ID)}
        update.assert_called_once_with(str(COURSE_ID), "owner", "Algorithms", "CSE 1")

def test_edit_missing_or_other_owner_is_not_found():
    with patch("app.api.courses.update_course", return_value=None):
        with pytest.raises(HTTPException) as error:
            edit(COURSE_ID, CreateCourseRequest(name="Algorithms"), "other")
        assert error.value.status_code == 404

def test_edit_rejects_whitespace_only():
    with patch("app.api.courses.update_course") as update:
        with pytest.raises(HTTPException) as error:
            edit(COURSE_ID, CreateCourseRequest(name="  "), "owner")
        assert error.value.status_code == 422
        update.assert_not_called()
