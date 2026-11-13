# Tests

Tests directory is currently empty. Tests were removed as they heavily depended on seeding infrastructure.

## Running Tests

Tests require a database and Redis. To run tests:

```bash
# Start dependencies
cd .. && make test-deps

# Run tests
cd backend && TEST_DATABASE_URL="postgresql+asyncpg://logs:postgres_pass@localhost:55432/logs_manager_test?sslmode=disable" TEST_REDIS_PORT=56379 uv run pytest
```