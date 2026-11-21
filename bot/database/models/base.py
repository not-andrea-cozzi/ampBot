"""Base dichiarativa unica per tutti i modelli ORM."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
