"""Application errors mapped to the public HTTP error envelope."""


class ApiError(Exception):
    def __init__(self, status, code, message=None):
        self.status, self.code, self.message = status, code, message or code


def fail(code, status=409):
    raise ApiError(status, code)
