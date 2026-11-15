"""Read-only notification use case."""

from __future__ import annotations

from app.application.commands import ListNotifications
from app.application.common import PageResult
from app.application.exceptions import NotFoundError
from app.application.use_cases.base import UseCase
from app.domain.entities.notification import Notification


class ListNotificationsUseCase(UseCase):
    def execute(self, command: ListNotifications) -> PageResult[Notification]:
        if self.uow.customers.get(command.customer_id) is None:
            raise NotFoundError.for_resource("customer", command.customer_id)
        return self.uow.notifications.list_by_customer(
            command.customer_id, limit=command.limit, offset=command.offset
        )
