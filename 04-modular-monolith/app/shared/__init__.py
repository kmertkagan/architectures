"""Shared kernel.

Only small, stable vocabulary lives here: money, email, pagination, errors,
clock and database primitives. The kernel never imports a module; modules may
import the kernel. If a type here needs business knowledge about customers,
products or orders, it belongs inside a module instead.
"""
