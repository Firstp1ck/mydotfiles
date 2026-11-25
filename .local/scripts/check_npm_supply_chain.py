#!/usr/bin/env python3
"""Find installed npm packages matching an exact affected-version denylist.

The denylist is the list supplied for the Mini Shai-Hulud npm incident. The
scanner is offline and read-only: it reads package.json files below
node_modules and never imports packages or runs lifecycle scripts.

Exit codes: 0 = clean, 1 = affected install(s) found, 2 = scan/config error.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Iterable

# One-off versions. Consecutive patch runs are represented in RANGE_SPECS.
EXACT_SPECS = r"""
@adminide-stack/clock-tik-browser|12.0.24
@adminide-stack/yantra-mobile|12.0.33
@cacheable/memory|2.2.1
@cacheable/net|2.1.1
@cacheable/node-cache|3.1.2
@cacheable/utils|2.5.1
@deliveroo/determinator|0.2.1
@deliveroo/reevent|1.0.1
@nebula.js/cli|7.1.2
@nebula.js/cli-build|7.1.2
@nebula.js/cli-sense|7.1.2
@nebula.js/cli-serve|7.1.2
@nebula.js/locale|0.6.2
@nebula.js/nucleus|0.5.1
@nebula.js/sn-action-button|2.3.1
@nebula.js/sn-animator|2.13.1
@nebula.js/sn-distributionplot|1.0.7
@nebula.js/sn-layout-container|4.4.1
@nebula.js/sn-line-chart|2.7.1
@nebula.js/sn-listbox|0.19.3
@nebula.js/sn-map|0.12.7
@nebula.js/sn-nav-menu|0.14.2
@nebula.js/sn-org-chart|1.7.1
@nebula.js/sn-shape|1.5.1
@nebula.js/sn-slider|0.20.1
@nebula.js/sn-tabbed-container|2.4.1
@nebula.js/snapshooter|0.6.1
@nebula.js/stardust|7.1.2
@nebula.js/test-utils|0.6.1
@nebula.js/theme|0.6.1
@picsart/ai-sdk|3.32.2
@picsart/gen-ai|2.55.11
@qlik/api|2.14.2
@qlik/browserslist-config|3.0.2
@qlik/carbon-core|2.1.1
@qlik/carboncopy|1.1.6
@qlik/design-tokens|1.3.13
@qlik/dts-bundler|2.0.3
@qlik/embed-react|2.5.3
@qlik/embed-runtime|1.6.4
@qlik/embed-svelte|1.1.4
@qlik/embed-web-components|1.7.3
@qlik/eslint-config|2.0.20
@qlik/eslint-config-base|0.1.1
@qlik/eslint-config-react|0.1.1
@qlik/eslint-config-svelte|0.1.1
@qlik/eslint-config-vue|0.1.1
@qlik/nebula-table-utils|2.6.9
@qlik/oxfmt-config|0.1.6
@qlik/oxlint-config|0.7.2
@qlik/prettier-config|1.0.3
@qlik/react-native-simple-grid|1.5.5
@qlik/runtime-module-loader|1.5.1
@qlik/sdk|0.28.1
@qlik/sprout-design-docs|1.0.2
@qlik/sprout-gesture|0.0.13
@qlik/sprout-icons|0.12.3
@qlik/sprout-react|6.45.3
@qlik/sprout-react-table|0.16.7
@qlik/tsconfig|1.0.3
@umacloud/cli-darwin-arm64|1.0.74
@umacloud/cli-darwin-x64|1.0.74
@umacloud/cli-linux-arm64|1.0.74
@umacloud/cli-linux-musl-arm64|1.0.74
@umacloud/cli-linux-musl-x64|1.0.74
@umacloud/cli-linux-x64|1.0.74
@umacloud/cli-win32-x64|1.0.74
@umacloud/knowledge|1.0.74
@workbench-stack/core|3.9.8
cache-manager|7.2.10
cacheable|2.5.1
cacheable-request|13.0.20
ecto|5.0.1
file-entry-cache|11.1.6
flat-cache|6.1.24
hamus.js|0.4.1
http-metrics-middleware|2.2.2
keyv|6.0.0
picasso-plugin-hammer|2.11.6
picasso-plugin-q|2.11.6
picasso.js|2.11.6
qlik-chart-modules|1.1.1
qlik-modifiers|0.10.1
qlik-object-conversion|0.17.2
server-hemera-mongo|0.0.12
sn-listbox|0.3.3
umadev|1.0.74
workbench-browser-server|0.0.2
"""

# package|version-prefix|first-final-component|last-final-component (inclusive)
RANGE_SPECS = r"""
@arv-bedrock/auth|1.1.|7|8
@arv-bedrock/auth-admin|1.0.|2|3
@arv-bedrock/auth-sso|1.6.|1|2
@arv-bedrock/auth-sso-backend|1.7.|1|2
@arv-bedrock/logger|1.7.|1|2
@hubsync/web-sdk-react|6.3.|7|33
@onereach/authorizer-helper|0.0.|11|13
@onereach/bandwidth-steps-voice-bxml|0.1.|1|3
@onereach/billing-dto|27.2.|1|3
@onereach/billing-shared|27.2.|1|3
@onereach/cb-schema-translator|1.3.|1|3
@onereach/channel-transformer|0.0.|66|68
@onereach/channel-transformers|0.0.|5|7
@onereach/ckeditor5-build-classic|30.0.|1|3
@onereach/condition-builder|1.0.|8|10
@onereach/content-builder|0.0.|18|20
@onereach/content-builder-template-compiler|0.0.|3|5
@onereach/expression-components|9.1.|1|3
@onereach/font-icons|27.0.|2|4
@onereach/get-version-data|3.1.|2|4
@onereach/idw-apps|0.1.|3|5
@onereach/idw-contracts|0.1.|2|4
@onereach/idw-init-account-resources|1.0.|1|3
@onereach/idw-sdk|0.1.|2|4
@onereach/idw-ui-components|0.1.|2|4
@onereach/lambda-invocation|1.2.|1|3
@onereach/messengers-infobip-sdk|0.1.|1|3
@onereach/or-browser|0.0.|48|50
@onereach/or-browser-next|0.0.|11|13
@onereach/or-content-builder-renderer|0.0.|2|4
@onereach/or-file-uploader-next|0.0.|8|10
@onereach/or-pro|1.13.|1|3
@onereach/or-sdk-agent-cli|0.0.|6|8
@onereach/orest-cli|2.4.|1|3
@onereach/orest-input-cli|1.18.|1|3
@onereach/orest-jest-presets|0.0.|3|5
@onereach/orest-vue-demi-vue2|0.0.|4|6
@onereach/orest-vue-demi-vue3|0.0.|4|6
@onereach/orest-vue3|0.0.|4|6
@onereach/phonenumber-interpreter|0.0.|18|20
@onereach/pnpm-audit-junit|1.0.|3|5
@onereach/postcss-scoped-selector|1.2.|1|3
@onereach/regex-helper|0.5.|16|18
@onereach/regular-expressions|0.5.|23|25
@onereach/regular-expressions-test|0.0.|4|6
@onereach/rwc-client|6.4.|7|9
@onereach/salesforce-miaw-client|0.0.|3|5
@onereach/si-a-button|0.0.|3|5
@onereach/si-alert|0.4.|11|13
@onereach/si-checkbox|0.6.|5|7
@onereach/si-checkbox-group|0.3.|5|7
@onereach/si-code|0.6.|4|6
@onereach/si-collapsible-group|0.6.|4|6
@onereach/si-copyable-text|0.4.|11|13
@onereach/si-datepicker|0.4.|5|7
@onereach/si-divider|0.4.|11|13
@onereach/si-dropdown-advanced|0.4.|5|7
@onereach/si-dropdown-simple|0.4.|5|7
@onereach/si-header|0.4.|11|14
@onereach/si-list|0.7.|4|6
@onereach/si-merge-tag-input|0.4.|5|7
@onereach/si-radio-group|0.3.|5|7
@onereach/si-root|0.9.|4|6
@onereach/si-select|0.1.|3|5
@onereach/si-step-chooser|0.4.|4|6
@onereach/si-switch|0.4.|5|7
@onereach/si-text-message|0.4.|5|7
@onereach/si-textinput|0.5.|5|7
@onereach/si-validated-timestring-input|0.3.|5|7
@onereach/slack-helpers|1.0.|3|5
@onereach/ssml-editor|2.0.|12|14
@onereach/step-components|0.1.|37|39
@onereach/step-conversation|1.0.|41|43
@onereach/step-run-snowflake-query|0.1.|1|3
@onereach/step-voice|7.0.|32|34
@onereach/styles|27.0.|2|4
@onereach/time-interpreter|1.0.|30|32
@onereach/ts-memoize|1.0.|2|4
@onereach/types-contacts-api|9.0.|8|10
@onereach/ui-components|27.0.|2|4
@onereach/ui-components-common|27.0.|2|4
@onereach/ui-components-vue2|27.0.|2|4
@onereach/v-event-calendar|0.1.|22|24
@onereach/webform|0.3.|13|15
@or-sdk/account-settings|1.3.|6|8
@or-sdk/accounts|2.3.|5|7
@or-sdk/adapters|0.3.|6|8
@or-sdk/agents|4.21.|3|5
@or-sdk/api-tokens|1.4.|2|4
@or-sdk/api-tokens-lambda|1.4.|2|4
@or-sdk/apps|1.2.|6|8
@or-sdk/auth|0.38.|1|3
@or-sdk/authorizer|0.26.|7|9
@or-sdk/base|0.44.|4|6
@or-sdk/billing|27.2.|1|3
@or-sdk/billing-internal|27.2.|1|3
@or-sdk/bot-templates|2.2.|5|7
@or-sdk/bots|1.7.|1|3
@or-sdk/card-templates|2.2.|5|7
@or-sdk/cards|1.2.|5|7
@or-sdk/ccp|10.15.|4|6
@or-sdk/chat|0.3.|1|3
@or-sdk/contacts|4.7.|5|7
@or-sdk/content-request|0.2.|6|8
@or-sdk/data-hub|0.26.|5|7
@or-sdk/data-hub-svc|2.3.|5|7
@or-sdk/deployer|1.7.|5|7
@or-sdk/deployments|2.1.|5|7
@or-sdk/discovery|1.12.|1|3
@or-sdk/druid|1.4.|7|9
@or-sdk/event-manager|1.1.|5|7
@or-sdk/files|3.11.|6|8
@or-sdk/files-sync-node|0.1.|8|10
@or-sdk/flow-templates|2.1.|5|7
@or-sdk/flows|2.7.|8|10
@or-sdk/graph|1.10.|5|7
@or-sdk/hitl|0.41.|1|3
@or-sdk/identifiers|0.27.|6|8
@or-sdk/idw|9.0.|4|6
@or-sdk/idw-public|1.6.|6|8
@or-sdk/idw-skill|1.4.|1|3
@or-sdk/invitations|1.4.|8|10
@or-sdk/key-value-storage|0.28.|6|8
@or-sdk/keys|1.2.|6|8
@or-sdk/knowledge-models|0.25.|5|7
@or-sdk/library|0.5.|6|8
@or-sdk/library-categories|0.2.|6|8
@or-sdk/library-source|0.4.|5|7
@or-sdk/library-types-v1|9.0.|1|3
@or-sdk/library-types-v2|9.0.|1|3
@or-sdk/lookup|1.25.|1|3
@or-sdk/markdowner|0.5.|1|3
@or-sdk/mcp-tools|0.5.|2|4
@or-sdk/notifications|1.7.|5|7
@or-sdk/password|1.3.|6|8
@or-sdk/payments|3.2.|5|7
@or-sdk/permissions|2.8.|1|3
@or-sdk/permissions-cli|1.4.|1|3
@or-sdk/permissions-lambda|2.5.|1|3
@or-sdk/pgsql|1.5.|1|3
@or-sdk/providers|0.3.|6|8
@or-sdk/qna|3.4.|2|4
@or-sdk/queue-manager|1.4.|6|8
@or-sdk/sdk-api|0.29.|2|4
@or-sdk/settings|0.25.|6|8
@or-sdk/sku-builder|2.5.|1|3
@or-sdk/source|2.1.|5|7
@or-sdk/source-api|1.1.|1|3
@or-sdk/step-templates|2.2.|5|7
@or-sdk/store|2.1.|5|7
@or-sdk/tables|0.28.|5|7
@or-sdk/tags|1.1.|5|7
@or-sdk/tickets|1.9.|5|7
@or-sdk/transcripts|1.2.|5|7
@or-sdk/users|3.8.|1|3
@or-sdk/view-templates|2.2.|5|7
@or-sdk/views|3.1.|5|7
@or-sdk/web-search|0.6.|1|3
@ornikar/apollo-link-timeout|1.4.|2|11
@ornikar/babel-preset-base|6.0.|3|14
@ornikar/babel-preset-kitt-universal|8.0.|3|12
@ornikar/babel-preset-react|6.1.|4|14
@ornikar/browserslist-config|8.0.|3|11
@ornikar/commitlint-config|8.3.|2|12
@ornikar/eslint-config|24.0.|1|12
@ornikar/eslint-config-babel|24.0.|1|12
@ornikar/eslint-config-babel-use|13.2.|1|12
@ornikar/eslint-config-formatjs|24.0.|1|10
@ornikar/eslint-config-node|12.2.|1|10
@ornikar/eslint-config-react|24.0.|1|11
@ornikar/eslint-config-typescript|24.0.|1|10
@ornikar/eslint-config-typescript-nestjs|24.0.|1|11
@ornikar/eslint-config-typescript-react|24.0.|1|11
@ornikar/eslint-plugin-neverthrow|1.3.|1|12
@ornikar/eslint-plugin-ornikar|24.0.|1|11
@ornikar/graphql-config|1.1.|1|11
@ornikar/intl-config|10.0.|2|9
@ornikar/jest-config|13.0.|3|13
@ornikar/jest-config-react|18.0.|2|11
@ornikar/jest-config-react-native|17.0.|2|12
@ornikar/jest-config-react-native-web|12.0.|3|13
@ornikar/kitt2|1.0.|1|11
@ornikar/lerna-config|11.0.|1|11
@ornikar/monorepo-config|14.3.|2|13
@ornikar/postcss-config|9.1.|2|12
@ornikar/prettier-config|9.0.|3|11
@ornikar/prismic-components|0.0.|2|12
@ornikar/react-modern-calendar-datepicker|3.2.|1|11
@ornikar/react-native-svg-transformer|1.0.|6|12
@ornikar/renovate-config|9.0.|2|13
@ornikar/repo-config|15.3.|3|13
@ornikar/repo-config-react|13.0.|8|19
@ornikar/repo-config-react-legacy-css|15.1.|2|13
@ornikar/rollup-config|11.1.|2|13
@ornikar/rollup-plugin-postcss|2.0.|5|15
@ornikar/slate-react-fork|1.0.|1|11
@ornikar/storybook-config|12.1.|2|10
@ornikar/stylelint-config|14.0.|3|13
@ornikar/typed-css-modules-loader|0.8.|2|12
@ornikar/webpack-config|12.0.|2|12
@servicetitan/acquisition-functions|5.22.|1|7
@servicetitan/admin-layout|2.4.|3|9
@servicetitan/admin-sql-table|1.0.|14|20
@servicetitan/ajax-handlers|38.1.|1|7
@servicetitan/anvil-css-utilities|14.5.|4|10
@servicetitan/anvil-fonts|14.5.|4|10
@servicetitan/anvil-icon|0.5.|1|7
@servicetitan/anvil-icons|14.5.|4|10
@servicetitan/anvil-react|0.11.|3|9
@servicetitan/anvil-themes|14.5.|4|10
@servicetitan/anvil-token|0.4.|1|7
@servicetitan/anvil2|3.9.|1|7
@servicetitan/anvil2-codemods|0.11.|2|8
@servicetitan/anvil2-ext-atlas|4.0.|2|8
@servicetitan/anvil2-ext-charts|0.2.|4|10
@servicetitan/anvil2-ext-common|0.7.|1|7
@servicetitan/anvil2-ext-mwv|0.0.|5|11
@servicetitan/anvil2-illustrations|1.0.|2|8
@servicetitan/anvil2-mcp|0.0.|9|15
@servicetitan/assist-ui|2.1.|1|7
@servicetitan/assist-utils|1.1.|2|8
@servicetitan/carto-charts-core|0.0.|2|8
@servicetitan/carto-charts-react|0.0.|2|8
@servicetitan/carto-charts-rn|0.0.|2|8
@servicetitan/carto-react-kit|0.8.|4|10
@servicetitan/carto-rn-kit|0.0.|10|16
@servicetitan/carto-tokens|0.3.|1|7
@servicetitan/component-usage|28.5.|1|7
@servicetitan/confirm|41.3.|1|7
@servicetitan/confirm-navigation|41.3.|1|7
@servicetitan/contentful|0.0.|3|9
@servicetitan/contentful-proxy|1.1.|12|18
@servicetitan/cp-api|1.115.|1|7
@servicetitan/cp-mfe|1.115.|1|7
@servicetitan/cp-mfe-dev|1.115.|1|7
@servicetitan/cp-react-hooks|1.115.|1|7
@servicetitan/cp-ui|1.115.|1|7
@servicetitan/culture|41.3.|1|7
@servicetitan/data-query|41.3.|1|7
@servicetitan/datadog-rum|38.1.|1|7
@servicetitan/datetime-utils|41.3.|1|7
@servicetitan/design-system|14.5.|4|10
@servicetitan/docs-anvil-uikit-contrib|41.3.|1|7
@servicetitan/docs-uikit|38.1.|1|7
@servicetitan/document-title|2.4.|1|7
@servicetitan/dte-pdf-editor|1.76.|1|7
@servicetitan/dte-unlayer|0.150.|1|7
@servicetitan/eh-module-communication|0.2.|1|7
@servicetitan/error-boundary|38.1.|1|7
@servicetitan/eslint-config|38.1.|1|7
@servicetitan/eslint-plugin|38.1.|1|7
@servicetitan/eslint-plugin-decorators-declare|12.8.|15|21
@servicetitan/eslint-plugin-folder-schema|38.1.|1|7
@servicetitan/eslint-plugin-mobx-6|12.8.|15|20
@servicetitan/eslint-plugin-processors-stub|12.8.|15|21
@servicetitan/examples|1.2.|5|11
@servicetitan/feature-spotlight|3.9.|1|7
@servicetitan/folder-lint|38.1.|1|7
@servicetitan/forge|0.5.|1|7
@servicetitan/form|41.3.|1|7
@servicetitan/form-state|41.3.|1|7
@servicetitan/grid|0.0.|63|69
@servicetitan/hammer-icon|1.2.|1|7
@servicetitan/hammer-react|1.42.|2|8
@servicetitan/hammer-token|3.1.|1|7
@servicetitan/hash-browser-router|38.1.|1|7
@servicetitan/help-center|1.0.|8|14
@servicetitan/html-sketchapp|4.2.|8|14
@servicetitan/install|38.1.|1|7
@servicetitan/intl|7.2.|1|7
@servicetitan/json-render-react|0.4.|6|12
@servicetitan/kendo-theme|0.0.|27|33
@servicetitan/ko-bridge|38.1.|1|7
@servicetitan/launchdarkly-service|38.1.|1|7
@servicetitan/lazy-module|38.1.|1|7
@servicetitan/ld-type-generator|0.2.|1|7
@servicetitan/line-item-editor|1.5.|1|7
@servicetitan/link-item|41.3.|1|7
@servicetitan/log-service|38.1.|1|7
@servicetitan/marketing-direct-mail-components|20.1.|1|7
@servicetitan/marketing-email-components|20.2.|3|9
@servicetitan/marketing-form|0.1.|2|8
@servicetitan/marketing-global-route|1.14.|1|7
@servicetitan/marketing-integration-widgets|1.0.|40|46
@servicetitan/marketing-route|1.2.|1|7
@servicetitan/marketing-ui|9.3.|1|7
@servicetitan/marketing-widgets|1.0.|1|7
@servicetitan/measure-sheet-data|2.6.|1|7
@servicetitan/mfe-quick-actions|0.5.|49|55
@servicetitan/micro-frontend|0.0.|4|10
@servicetitan/microfront|0.0.|2|8
@servicetitan/microfront-auth|0.0.|5|11
@servicetitan/microfront-tests|0.0.|11|17
@servicetitan/microfront-utils|1.4.|1|7
@servicetitan/modularpayments-webfields|1.0.|53|59
@servicetitan/moneyout-api-client|1.29.|1|7
@servicetitan/mpa-components|2.5.|1|7
@servicetitan/navigation|14.1.|1|7
@servicetitan/notifications|41.3.|1|7
@servicetitan/onboarding-ui|18.5.|1|7
@servicetitan/quick-actions|1.15.|2|8
@servicetitan/react-hooks|7.7.|1|7
@servicetitan/react-ioc|38.1.|1|7
@servicetitan/responsive|6.1.|1|7
@servicetitan/restrict-imports|38.1.|1|7
@servicetitan/schema-comparison|0.1.|3|9
@servicetitan/skeleton|9.2.|4|10
@servicetitan/standalone-core-feature-gates|1.11.|4|10
@servicetitan/standalone-feature-flags|2.3.|2|8
@servicetitan/standalone-root|1.11.|3|9
@servicetitan/standalone-tm-api|1.1.|1|7
@servicetitan/standalone-ui|2.2.|4|10
@servicetitan/startup|38.1.|1|7
@servicetitan/startup-jest|2.2.|1|7
@servicetitan/startup-mfe-compat|0.5.|1|7
@servicetitan/startup-utils|38.1.|1|7
@servicetitan/stylelint-config|38.1.|1|7
@servicetitan/suppress-warnings|38.1.|1|7
@servicetitan/table|41.3.|1|7
@servicetitan/tanstack-query-mobx|6.2.|1|7
@servicetitan/temporal-lite|3.4.|1|7
@servicetitan/testing-library|6.6.|1|7
@servicetitan/thoughtspot-theme|1.7.|1|7
@servicetitan/time-zones|3.8.|1|7
@servicetitan/titan-chat-ui|7.1.|3|9
@servicetitan/titan-chat-ui-anvil2|9.0.|1|7
@servicetitan/titan-chat-ui-common|9.0.|1|7
@servicetitan/titan-chat-ui-cypress|2.1.|3|9
@servicetitan/titan-chatbot-api|9.0.|1|7
@servicetitan/titan-chatbot-client|2.1.|3|9
@servicetitan/titan-chatbot-ui|7.1.|3|9
@servicetitan/titan-chatbot-ui-anvil2|9.0.|1|7
@servicetitan/titan-chatbot-ui-cypress|9.0.|1|7
@servicetitan/tokens|12.9.|1|7
@servicetitan/toolbelt-shared-registry|1.14.|1|7
@servicetitan/uikit-docs|22.11.|1|7
@servicetitan/unit-tests|0.0.|2|8
@servicetitan/va-mfe-loader|1.1.|1|7
@servicetitan/web-components|38.1.|1|7
@servicetitan/widget-platform|5.6.|1|7
@servicetitan/widget-platform-monolith|5.6.|1|7
@thiennq/docs-viewer|1.6.|2|4
babel-plugin-linaria-css-to-undefined|0.3.|1|17
conv-context-next|1.0.|1|10
editable-contracts|0.0.|12|27
eslint-plugin-folder-schema|1.0.|6|21
example-js-project|1.0.|2|11
folder-lint|1.0.|6|21
frontend-orb|4.4.|1|18
native-frontend-orb|1.1.|4|19
pob-test-package-in-monorepo|5.2.|1|16
pob-test-typescript-package-in-monorepo|4.2.|1|17
rwc-client|0.29.|10|19
tslint-folder-schema|1.0.|6|21
verdaccio-okta-oauth|38.1.|1|16
verdaccio-tarball-local-storage|38.1.|1|16
"""


EXPECTED_PACKAGE_COUNT = 444
EXPECTED_VERSION_COUNT = 2234


def build_affected() -> dict[str, frozenset[str]]:
    affected: dict[str, set[str]] = {}
    for line in EXACT_SPECS.splitlines():
        if not line:
            continue
        name, version = line.split("|", 1)
        if name in affected:
            raise ValueError(f"duplicate affected package specification: {name}")
        affected[name] = {version}
    for line in RANGE_SPECS.splitlines():
        if not line:
            continue
        name, prefix, first_text, last_text = line.split("|")
        if name in affected:
            raise ValueError(f"duplicate affected package specification: {name}")
        first, last = int(first_text), int(last_text)
        if first > last:
            raise ValueError(f"invalid affected version range for {name}: {first}>{last}")
        affected[name] = {
            f"{prefix}{patch}" for patch in range(first, last + 1)
        }

    version_count = sum(map(len, affected.values()))
    if len(affected) != EXPECTED_PACKAGE_COUNT or version_count != EXPECTED_VERSION_COUNT:
        raise ValueError(
            "affected dataset size mismatch: "
            f"expected {EXPECTED_PACKAGE_COUNT} packages/{EXPECTED_VERSION_COUNT} versions, "
            f"got {len(affected)} packages/{version_count} versions"
        )
    return {name: frozenset(versions) for name, versions in affected.items()}


AFFECTED = build_affected()


def is_installed_manifest(path: Path) -> bool:
    """Return whether path is a package root manifest directly below node_modules."""
    package_dir = path.parent
    parent = package_dir.parent
    return parent.name == "node_modules" or (
        parent.name.startswith("@") and parent.parent.name == "node_modules"
    )


def find_node_modules(search_root: Path) -> tuple[list[Path], list[str]]:
    """Find node_modules roots without descending into each one twice."""
    warnings: list[str] = []
    try:
        root = search_root.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return [], [f"cannot access {search_root}: {exc}"]

    if not root.is_dir():
        return [], [f"not a directory: {root}"]
    if search_root.name == "node_modules" or root.name == "node_modules":
        return [root], []

    found: list[Path] = []
    for current, dirs, _files in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name not in {".git", ".hg", ".svn"}]
        if "node_modules" in dirs:
            found.append(Path(current) / "node_modules")
            dirs.remove("node_modules")
    return found, warnings


def npm_global_root() -> tuple[Path | None, str | None]:
    npm = shutil.which("npm")
    if npm is None:
        return None, "could not discover npm global root: npm is not in PATH"
    try:
        result = subprocess.run(
            [npm, "root", "--global"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired) as exc:
        return None, f"could not discover npm global root: {exc}"
    if result.returncode != 0 or not result.stdout.strip():
        detail = result.stderr.strip() or f"exit {result.returncode}"
        return None, f"could not discover npm global root: {detail}"
    path = Path(result.stdout.strip()).expanduser()
    return path, None


def iter_manifests(node_modules: Path, warnings: list[str]) -> Iterable[Path]:
    def onerror(exc: OSError) -> None:
        warnings.append(f"cannot read {exc.filename}: {exc.strerror}")

    for current, dirs, files in os.walk(node_modules, followlinks=False, onerror=onerror):
        # Do not traverse VCS metadata accidentally vendored into a package.
        dirs[:] = [name for name in dirs if name not in {".git", ".hg", ".svn"}]
        if "package.json" in files:
            manifest = Path(current) / "package.json"
            if is_installed_manifest(manifest):
                yield manifest

        # npm may install/workspace-link a package. Read that package's manifest,
        # but do not follow the link and risk cycles or scanning outside scope.
        for name in list(dirs):
            candidate_dir = Path(current) / name
            if candidate_dir.is_symlink():
                candidate = candidate_dir / "package.json"
                if is_installed_manifest(candidate) and candidate.is_file():
                    yield candidate


def scan(node_modules_roots: Iterable[Path]) -> tuple[list[dict[str, str]], int, list[str]]:
    findings: list[dict[str, str]] = []
    warnings: list[str] = []
    scanned = 0
    seen: set[str] = set()

    for root in node_modules_roots:
        try:
            resolved_root = root.expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            warnings.append(f"cannot access node_modules root {root}: {exc}")
            continue
        if not resolved_root.is_dir():
            warnings.append(f"not a directory: {resolved_root}")
            continue

        for manifest in iter_manifests(resolved_root, warnings):
            identity = os.path.normcase(str(manifest.absolute()))
            if identity in seen:
                continue
            seen.add(identity)
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                warnings.append(f"cannot parse {manifest}: {exc}")
                continue
            scanned += 1
            name = data.get("name")
            version = data.get("version")
            if not isinstance(name, str) or not isinstance(version, str):
                continue
            if version in AFFECTED.get(name, ()):
                findings.append(
                    {"name": name, "version": version, "manifest": str(manifest)}
                )

    findings.sort(key=lambda item: (item["name"], item["version"], item["manifest"]))
    return findings, scanned, warnings


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scan installed npm packages for exact affected name/version pairs.",
        epilog=(
            "By default, scan node_modules trees below the current directory and "
            "npm's global root. Lockfiles and Yarn Plug'n'Play archives are not scanned."
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="project, monorepo, or node_modules path (default: current directory)",
    )
    parser.add_argument(
        "--no-global",
        action="store_true",
        help="do not add the path reported by 'npm root --global'",
    )
    parser.add_argument("--json", action="store_true", help="emit one JSON report")
    parser.add_argument(
        "--list-affected",
        action="store_true",
        help="print the embedded affected name/version pairs and exit",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    if args.list_affected:
        for name in sorted(AFFECTED):
            for version in sorted(AFFECTED[name], key=lambda value: tuple(map(int, value.split(".")))):
                print(f"{name}@{version}")
        return 0

    requested = args.paths or [Path.cwd()]
    roots: list[Path] = []
    warnings: list[str] = []
    for path in requested:
        found, path_warnings = find_node_modules(path)
        roots.extend(found)
        warnings.extend(path_warnings)

    if not args.no_global:
        global_root, global_warning = npm_global_root()
        if global_root is not None:
            roots.append(global_root)
        if global_warning:
            warnings.append(global_warning)

    # Preserve order while avoiding duplicate scans across overlapping inputs.
    unique_roots: list[Path] = []
    seen_roots: set[str] = set()
    for root in roots:
        identity = os.path.normcase(str(root.expanduser().absolute()))
        if identity not in seen_roots:
            seen_roots.add(identity)
            unique_roots.append(root)

    findings, scanned, scan_warnings = scan(unique_roots)
    warnings.extend(scan_warnings)
    report = {
        "affected": findings,
        "affectedCount": len(findings),
        "manifestsScanned": scanned,
        "nodeModulesRoots": [str(path) for path in unique_roots],
        "warnings": warnings,
    }

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for finding in findings:
            print(
                f"AFFECTED {finding['name']}@{finding['version']} "
                f"({finding['manifest']})"
            )
        for warning in warnings:
            print(f"WARNING  {warning}", file=sys.stderr)
        status = "AFFECTED" if findings else ("INCOMPLETE" if warnings else "CLEAN")
        print(
            f"{status}: {len(findings)} affected install(s); "
            f"scanned {scanned} package manifest(s) in {len(unique_roots)} node_modules root(s)."
        )

    if findings:
        return 1
    if warnings:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
