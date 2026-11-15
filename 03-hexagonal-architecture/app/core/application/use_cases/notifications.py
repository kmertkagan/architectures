"""Read-only notification use case."""

from __future__ import annotations

from app.core.application.commands import ListNotifications
from app.core.application.common import PageResult
from app.core.application.exceptions import NotFoundError
from app.core.application.use_cases.base import UseCase
from app.core.domain.entities.notification import Notification


class ListNotificationsUseCase(UseCase):
    def execute(self, command: ListNotifications) -> PageResult[Notification]:
        if self.uow.customers.get(command.customer_id) is None:
            raise NotFoundError.for_resource("customer", command.customer_id)
        return self.uow.notifications.list_by_customer(
            command.customer_id, limit=command.limit, offset=command.offset
        )
