"""FastAPI dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from cargomind.services.container import Container


def get_container(request: Request) -> Container:
    return cast(Container, request.app.state.container)


def get_session(container: Annotated[Container, Depends(get_container)]) -> Iterator[Session]:
    with container.session() as session:
        yield session


ContainerDep = Annotated[Container, Depends(get_container)]
SessionDep = Annotated[Session, Depends(get_session)]
