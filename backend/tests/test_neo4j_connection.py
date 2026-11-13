from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from app.core.config import Settings
from app.db.neo4j import Neo4jConfigurationError, create_neo4j_driver


class Neo4jConnectionTests(unittest.TestCase):
    def test_password_is_required_before_opening_a_driver(self):
        configuration = Settings(neo4j_password="")

        with self.assertRaisesRegex(Neo4jConfigurationError, "NEO4J_PASSWORD"):
            create_neo4j_driver(configuration)

    def test_database_must_not_be_blank(self):
        configuration = Settings(
            neo4j_password="secret",
            neo4j_database="  ",
        )

        with self.assertRaisesRegex(Neo4jConfigurationError, "NEO4J_DATABASE"):
            create_neo4j_driver(configuration)

    @patch("app.db.neo4j.GraphDatabase.driver")
    def test_connectivity_failure_closes_the_driver(self, driver_factory):
        driver = Mock()
        driver.verify_connectivity.side_effect = RuntimeError("offline")
        driver_factory.return_value = driver
        configuration = Settings(
            neo4j_uri="bolt://neo4j.test:7687",
            neo4j_user="neo4j",
            neo4j_password="secret",
        )

        with self.assertRaisesRegex(RuntimeError, "offline"):
            create_neo4j_driver(configuration)

        driver.close.assert_called_once_with()

    @patch("app.db.neo4j.GraphDatabase.driver")
    def test_valid_settings_are_verified_before_use(self, driver_factory):
        driver = Mock()
        driver_factory.return_value = driver
        configuration = Settings(
            neo4j_uri="bolt://neo4j.test:7687",
            neo4j_user="graph-writer",
            neo4j_password="secret",
        )

        result = create_neo4j_driver(configuration)

        self.assertIs(result, driver)
        driver_factory.assert_called_once_with(
            "bolt://neo4j.test:7687",
            auth=("graph-writer", "secret"),
        )
        driver.verify_connectivity.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
