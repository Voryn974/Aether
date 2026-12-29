"""TLS setup for desktop providers and model downloads."""

import ssl
import unittest
from unittest.mock import patch

from aether import genio


class TLSContextTests(unittest.TestCase):
    def test_checks_server_identity(self):
        context = genio.tls_context()
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_mac_build_uses_system_roots_if_default_bundle_is_missing(self):
        with (
            patch.object(genio.sys, "platform", "darwin"),
            patch.object(genio.ssl, "create_default_context") as create,
        ):
            context = create.return_value
            context.cert_store_stats.return_value = {"x509_ca": 0}
            self.assertIs(genio.tls_context(), context)
            context.load_verify_locations.assert_called_once_with(cafile="/etc/ssl/cert.pem")
            context.load_verify_locations.reset_mock()
            context.cert_store_stats.return_value = {"x509_ca": 20}
            self.assertIs(genio.tls_context(), context)
            context.load_verify_locations.assert_not_called()
