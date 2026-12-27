"""Typed application queries shared by HTTP and publication adapters.

Database-backed queries accept a caller-owned ``AsyncSession``. They may read or
flush within that scope but never commit, roll back, close, or replace the session;
HTTP and public-export adapters retain transaction-lifetime ownership.
"""
