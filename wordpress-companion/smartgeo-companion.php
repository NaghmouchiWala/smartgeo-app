<?php
/**
 * Plugin Name: SmartGEO Companion
 * Description: Companion plugin for SmartGEO. Supports approved FAQ blocks and SEO-only meta description fields for supported WordPress SEO plugins.
 * Version: 0.3.2
 * Author: Galylio
 * Author URI: https://geo4seo.com
 * License: GPL-2.0-or-later
 * License URI: https://www.gnu.org/licenses/gpl-2.0.html
 * Text Domain: smartgeo-companion
 *
 * Copyright (c) 2026 Galylio / Mohamed Wassim Azaiez.
 */

if (!defined('ABSPATH')) {
    exit;
}

final class SmartGEO_Companion {
    const VERSION = '0.3.2';
    const NAMESPACE = 'smartgeo/v1';
    const FAQ_ENABLED_META = '_seo_opt_faq_enabled';
    const FAQ_DATA_META = '_seo_opt_faq_data';
    const FAQ_UPDATED_AT_META = '_seo_opt_faq_updated_at';
    const FAQ_SOURCE_META = '_seo_opt_faq_source';
    private static $rendered_faq_post_ids = array();

    public static function bootstrap() {
        add_action('rest_api_init', array(__CLASS__, 'register_routes'));
        add_filter('the_content', array(__CLASS__, 'render_faq_block'), 50);
        add_action('wp_footer', array(__CLASS__, 'render_faq_jsonld'), 100);
        add_filter('wpseo_metadesc', array(__CLASS__, 'filter_yoast_taxonomy_meta_description'), 20);
        add_filter('wpseo_opengraph_desc', array(__CLASS__, 'filter_yoast_taxonomy_meta_description'), 20);
        add_filter('wpseo_twitter_description', array(__CLASS__, 'filter_yoast_taxonomy_meta_description'), 20);
    }

    public static function capabilities() {
        $capabilities = array(
            'companion_installed',
            'companion_faq_render',
            'companion_jsonld_render',
            'companion_meta_sync',
        );
        if (self::supports_seo_routes()) {
            $capabilities[] = 'companion_seo_read';
            $capabilities[] = 'companion_meta_description_write';
            if (taxonomy_exists('product_cat')) {
                $capabilities[] = 'companion_taxonomy_sync';
                $capabilities[] = 'companion_taxonomy_meta_description_write';
            }
        }
        return $capabilities;
    }

    public static function supported_resource_types() {
        $types = array('post', 'page');
        if (post_type_exists('product')) {
            $types[] = 'product';
        }
        if (taxonomy_exists('product_cat')) {
            $types[] = 'product_cat';
        }
        return $types;
    }

    public static function register_routes() {
        register_rest_route(self::NAMESPACE, '/health', array(
            'methods' => 'GET',
            'callback' => array(__CLASS__, 'handle_health'),
            'permission_callback' => function () {
                if (current_user_can('edit_posts') || current_user_can('manage_options')) {
                    return true;
                }
                return new WP_Error(
                    'smartgeo_forbidden',
                    'You are not allowed to access SmartGEO Companion health.',
                    array('status' => rest_authorization_required_code())
                );
            },
        ));

        register_rest_route(self::NAMESPACE, '/resources/(?P<resource_type>[a-z_]+)/(?P<resource_id>\d+)/faq', array(
            array(
                'methods' => 'GET',
                'callback' => array(__CLASS__, 'handle_get_faq'),
                'permission_callback' => array(__CLASS__, 'can_edit_resource'),
            ),
            array(
                'methods' => 'POST',
                'callback' => array(__CLASS__, 'handle_upsert_faq'),
                'permission_callback' => array(__CLASS__, 'can_edit_resource'),
            ),
            array(
                'methods' => 'DELETE',
                'callback' => array(__CLASS__, 'handle_delete_faq'),
                'permission_callback' => array(__CLASS__, 'can_edit_resource'),
            ),
        ));

        register_rest_route(self::NAMESPACE, '/resources/(?P<resource_type>[a-z_]+)/(?P<resource_id>\d+)/seo', array(
            array(
                'methods' => 'GET',
                'callback' => array(__CLASS__, 'handle_get_seo'),
                'permission_callback' => array(__CLASS__, 'can_edit_resource'),
            ),
            array(
                'methods' => 'POST',
                'callback' => array(__CLASS__, 'handle_update_seo'),
                'permission_callback' => array(__CLASS__, 'can_edit_resource'),
            ),
        ));

        register_rest_route(self::NAMESPACE, '/taxonomies/(?P<taxonomy>[a-z_]+)/terms', array(
            'methods' => 'GET',
            'callback' => array(__CLASS__, 'handle_list_terms'),
            'permission_callback' => array(__CLASS__, 'can_sync_taxonomy'),
        ));
    }

    public static function handle_health() {
        $provider = self::detect_seo_provider();
        return rest_ensure_response(array(
            'plugin' => 'smartgeo-companion',
            'version' => self::VERSION,
            'capabilities' => self::capabilities(),
            'supported_resource_types' => self::supported_resource_types(),
            'seo_provider' => $provider,
            'seo_provider_details' => array(
                'supports_companion_seo' => self::supports_seo_provider($provider),
            ),
        ));
    }

    public static function can_edit_resource($request) {
        $resource_type = self::sanitize_resource_type($request->get_param('resource_type'));
        $resource_id = absint($request->get_param('resource_id'));
        if (!$resource_type || !$resource_id) {
            return new WP_Error(
                'smartgeo_invalid_resource',
                'Invalid resource type or resource ID.',
                array('status' => 404)
            );
        }
        if (self::is_taxonomy_resource($resource_type)) {
            $term = get_term($resource_id, $resource_type);
            if (!$term || is_wp_error($term)) {
                return new WP_Error(
                    'smartgeo_resource_not_found',
                    'The requested taxonomy term was not found.',
                    array('status' => 404)
                );
            }
            if (current_user_can('edit_term', $resource_id)) {
                return true;
            }
            return new WP_Error(
                'smartgeo_forbidden',
                'You are not allowed to edit this taxonomy term.',
                array('status' => rest_authorization_required_code())
            );
        }
        $post = get_post($resource_id);
        if (!$post || $post->post_type !== $resource_type) {
            return new WP_Error(
                'smartgeo_resource_not_found',
                'The requested resource was not found.',
                array('status' => 404)
            );
        }
        if (current_user_can('edit_post', $resource_id)) {
            return true;
        }
        return new WP_Error(
            'smartgeo_forbidden',
            'You are not allowed to edit this resource.',
            array('status' => rest_authorization_required_code())
        );
    }

    public static function can_sync_taxonomy($request) {
        $taxonomy = sanitize_key((string) $request->get_param('taxonomy'));
        if ($taxonomy !== 'product_cat' || !taxonomy_exists($taxonomy)) {
            return new WP_Error(
                'smartgeo_taxonomy_not_supported',
                'This taxonomy is not supported by SmartGEO Companion.',
                array('status' => 404)
            );
        }
        if (current_user_can('edit_posts') || current_user_can('manage_product_terms') || current_user_can('manage_options')) {
            return true;
        }
        return new WP_Error(
            'smartgeo_forbidden',
            'You are not allowed to sync this taxonomy.',
            array('status' => rest_authorization_required_code())
        );
    }

    public static function handle_list_terms($request) {
        $taxonomy = sanitize_key((string) $request->get_param('taxonomy'));
        if ($taxonomy !== 'product_cat' || !taxonomy_exists($taxonomy)) {
            return new WP_Error(
                'smartgeo_taxonomy_not_supported',
                'This taxonomy is not supported by SmartGEO Companion.',
                array('status' => 404)
            );
        }

        $terms = get_terms(array(
            'taxonomy' => $taxonomy,
            'hide_empty' => false,
        ));
        if (is_wp_error($terms)) {
            return $terms;
        }

        $items = array();
        foreach ($terms as $term) {
            $link = get_term_link($term, $taxonomy);
            if (is_wp_error($link)) {
                $link = '';
            }
            $items[] = array(
                'id' => (int) $term->term_id,
                'slug' => (string) $term->slug,
                'name' => (string) $term->name,
                'taxonomy' => $taxonomy,
                'link' => (string) $link,
            );
        }

        return rest_ensure_response(array('items' => $items));
    }

    public static function handle_get_faq($request) {
        if (self::is_taxonomy_resource(self::sanitize_resource_type($request->get_param('resource_type')))) {
            return new WP_Error(
                'smartgeo_faq_taxonomy_unsupported',
                'FAQ blocks are only supported on posts, pages, and products.',
                array('status' => 400)
            );
        }
        $post_id = absint($request->get_param('resource_id'));
        $state = self::get_faq_state($post_id);
        $state['renderable'] = self::is_renderable_faq_state($state);
        return rest_ensure_response($state);
    }

    public static function handle_upsert_faq($request) {
        if (self::is_taxonomy_resource(self::sanitize_resource_type($request->get_param('resource_type')))) {
            return new WP_Error(
                'smartgeo_faq_taxonomy_unsupported',
                'FAQ blocks are only supported on posts, pages, and products.',
                array('status' => 400)
            );
        }
        $post_id = absint($request->get_param('resource_id'));
        $payload = $request->get_json_params();
        if (!is_array($payload)) {
            return new WP_Error('smartgeo_invalid_payload', 'Invalid FAQ payload.', array('status' => 400));
        }

        $enabled = array_key_exists('enabled', $payload) ? (bool) $payload['enabled'] : true;
        $faq_data = self::sanitize_faq_payload($payload);
        $faq_count = count($faq_data['faq_candidates']);
        if ($faq_count < 3 || $faq_count > 5 || empty($faq_data['jsonld'])) {
            return new WP_Error(
                'smartgeo_invalid_faq',
                'FAQ payload must include 3 to 5 FAQ items and a valid FAQPage JSON-LD payload.',
                array('status' => 400)
            );
        }

        update_post_meta($post_id, self::FAQ_ENABLED_META, $enabled ? '1' : '0');
        update_post_meta($post_id, self::FAQ_DATA_META, wp_json_encode($faq_data));
        update_post_meta($post_id, self::FAQ_UPDATED_AT_META, gmdate('c'));
        update_post_meta($post_id, self::FAQ_SOURCE_META, wp_json_encode(self::sanitize_source($payload['source'] ?? array())));

        return rest_ensure_response(self::get_faq_state($post_id));
    }

    public static function handle_delete_faq($request) {
        if (self::is_taxonomy_resource(self::sanitize_resource_type($request->get_param('resource_type')))) {
            return new WP_Error(
                'smartgeo_faq_taxonomy_unsupported',
                'FAQ blocks are only supported on posts, pages, and products.',
                array('status' => 400)
            );
        }
        $post_id = absint($request->get_param('resource_id'));
        update_post_meta($post_id, self::FAQ_ENABLED_META, '0');
        delete_post_meta($post_id, self::FAQ_DATA_META);
        update_post_meta($post_id, self::FAQ_UPDATED_AT_META, gmdate('c'));
        delete_post_meta($post_id, self::FAQ_SOURCE_META);

        return rest_ensure_response(self::get_faq_state($post_id));
    }

    public static function handle_get_seo($request) {
        $resource_type = self::sanitize_resource_type($request->get_param('resource_type'));
        $resource_id = absint($request->get_param('resource_id'));
        return rest_ensure_response(self::get_seo_state($resource_id, $resource_type));
    }

    public static function handle_update_seo($request) {
        $resource_type = self::sanitize_resource_type($request->get_param('resource_type'));
        $resource_id = absint($request->get_param('resource_id'));
        $payload = $request->get_json_params();
        if (!is_array($payload)) {
            return new WP_Error('smartgeo_invalid_payload', 'Invalid SEO payload.', array('status' => 400));
        }

        $provider = self::detect_seo_provider();
        if (!self::supports_seo_provider($provider)) {
            return new WP_Error(
                'smartgeo_unsupported_seo_provider',
                'This WordPress SEO setup is not yet supported for Companion SEO writes.',
                array('status' => 409)
            );
        }

        if (array_key_exists('seo_title', $payload)) {
            return new WP_Error(
                'smartgeo_unsupported_seo_field',
                'SEO title publishing is not enabled in this Companion version.',
                array('status' => 400)
            );
        }

        $keys = self::seo_meta_keys($provider);
        if (empty($keys['description'])) {
            return new WP_Error(
                'smartgeo_missing_seo_keys',
                'SEO meta keys could not be resolved for this provider.',
                array('status' => 409)
            );
        }

        if (array_key_exists('meta_description', $payload)) {
            $updated = self::update_meta_description($resource_id, $resource_type, $keys, sanitize_text_field((string) $payload['meta_description']));
            if (is_wp_error($updated)) {
                return $updated;
            }
            return rest_ensure_response(self::get_seo_state($resource_id, $resource_type));
        }

        if (!array_key_exists('meta_description', $payload)) {
            return new WP_Error(
                'smartgeo_empty_seo_update',
                'No supported SEO fields were provided to update.',
                array('status' => 400)
            );
        }
    }

    private static function sanitize_resource_type($resource_type) {
        $resource_type = sanitize_key((string) $resource_type);
        if (!in_array($resource_type, self::supported_resource_types(), true)) {
            return '';
        }
        return $resource_type;
    }

    private static function is_taxonomy_resource($resource_type) {
        return in_array((string) $resource_type, array('product_cat'), true);
    }

    private static function detect_seo_provider() {
        if (class_exists('WPSEO_Meta')) {
            return 'yoast';
        }
        if (defined('RANK_MATH_VERSION') || class_exists('RankMath') || class_exists('RankMath\\Admin\\Admin_Helper')) {
            return 'rankmath';
        }
        if (defined('SEOPRESS_VERSION') || function_exists('seopress_get_service')) {
            return 'seopress';
        }
        if (defined('AIOSEO_VERSION') || class_exists('AIOSEO\\Plugin\\Common\\Main')) {
            return 'aioseo';
        }
        return 'unknown';
    }

    private static function supports_seo_provider($provider) {
        return in_array((string) $provider, array('yoast', 'rankmath'), true);
    }

    private static function supports_seo_routes() {
        return self::supports_seo_provider(self::detect_seo_provider());
    }

    private static function seo_meta_keys($provider) {
        if ($provider === 'yoast') {
            return array(
                'title' => '_yoast_wpseo_title',
                'description' => '_yoast_wpseo_metadesc',
            );
        }
        if ($provider === 'rankmath') {
            return array(
                'title' => 'rank_math_title',
                'description' => 'rank_math_description',
            );
        }
        return array(
            'title' => '',
            'description' => '',
        );
    }

    private static function get_seo_state($resource_id, $resource_type = 'post') {
        $provider = self::detect_seo_provider();
        $keys = self::seo_meta_keys($provider);
        $post_title = '';
        $seo_title = '';
        $meta_description = '';

        if (self::is_taxonomy_resource($resource_type)) {
            $term = get_term($resource_id, $resource_type);
            $post_title = ($term && !is_wp_error($term)) ? (string) $term->name : '';
            $seo_title = self::get_taxonomy_seo_value($resource_id, $resource_type, $provider, 'title');
            $meta_description = self::get_taxonomy_seo_value($resource_id, $resource_type, $provider, 'description');
        } else {
            $post = get_post($resource_id);
            $post_title = $post ? (string) $post->post_title : '';
            if (!empty($keys['title'])) {
                $seo_title = (string) get_post_meta($resource_id, $keys['title'], true);
            }
            if (!empty($keys['description'])) {
                $meta_description = (string) get_post_meta($resource_id, $keys['description'], true);
            }
        }

        return array(
            'provider' => $provider,
            'supported' => self::supports_seo_provider($provider),
            'seo_title' => $seo_title,
            'meta_description' => $meta_description,
            'post_title' => $post_title,
        );
    }

    private static function get_taxonomy_seo_value($term_id, $taxonomy, $provider, $field) {
        if ($provider === 'yoast') {
            if (!class_exists('WPSEO_Taxonomy_Meta')) {
                return '';
            }
            $yoast_key = $field === 'description' ? 'desc' : 'title';
            return (string) WPSEO_Taxonomy_Meta::get_term_meta($term_id, $taxonomy, $yoast_key);
        }
        if ($provider === 'rankmath') {
            $key = $field === 'description' ? 'rank_math_description' : 'rank_math_title';
            return (string) get_term_meta($term_id, $key, true);
        }
        return '';
    }

    private static function update_meta_description($resource_id, $resource_type, $keys, $value) {
        if (self::is_taxonomy_resource($resource_type)) {
            $provider = self::detect_seo_provider();
            if ($provider === 'yoast') {
                if (!class_exists('WPSEO_Taxonomy_Meta')) {
                    return new WP_Error(
                        'smartgeo_taxonomy_seo_unavailable',
                        'Yoast taxonomy SEO fields are not available on this site.',
                        array('status' => 409)
                    );
                }
                WPSEO_Taxonomy_Meta::set_value($resource_id, $resource_type, 'desc', $value);
                self::clear_taxonomy_seo_cache($resource_id, $resource_type);
                return true;
            }
            if ($provider === 'rankmath') {
                update_term_meta($resource_id, 'rank_math_description', $value);
                self::clear_taxonomy_seo_cache($resource_id, $resource_type);
                return true;
            }
            return new WP_Error(
                'smartgeo_taxonomy_seo_unsupported',
                'This taxonomy SEO provider is not supported yet.',
                array('status' => 409)
            );
        }

        update_post_meta($resource_id, $keys['description'], $value);
        return true;
    }

    public static function filter_yoast_taxonomy_meta_description($description) {
        if (is_admin() || !is_tax('product_cat')) {
            return $description;
        }
        $term = get_queried_object();
        if (!$term || !isset($term->term_id)) {
            return $description;
        }
        $stored = self::get_taxonomy_seo_value((int) $term->term_id, 'product_cat', 'yoast', 'description');
        $stored = trim(wp_strip_all_tags((string) $stored));
        if ($stored === '') {
            return $description;
        }
        return $stored;
    }

    private static function clear_taxonomy_seo_cache($term_id, $taxonomy) {
        clean_term_cache((int) $term_id, (string) $taxonomy);

        if (function_exists('wp_cache_flush_group')) {
            wp_cache_flush_group('terms');
        }

        if (function_exists('rocket_clean_term')) {
            $reflection = new ReflectionFunction('rocket_clean_term');
            if ($reflection->getNumberOfParameters() >= 2) {
                rocket_clean_term((int) $term_id, (string) $taxonomy);
            } else {
                rocket_clean_term((int) $term_id);
            }
        } elseif (function_exists('rocket_clean_domain')) {
            rocket_clean_domain();
        }

        if (function_exists('w3tc_flush_all')) {
            w3tc_flush_all();
        }

        if (function_exists('wp_cache_clear_cache')) {
            wp_cache_clear_cache();
        }
    }

    private static function sanitize_source($source) {
        if (!is_array($source)) {
            return array();
        }
        $out = array();
        foreach ($source as $key => $value) {
            $clean_key = sanitize_key((string) $key);
            if ($clean_key === '') {
                continue;
            }
            $out[$clean_key] = sanitize_text_field((string) $value);
        }
        return $out;
    }

    private static function sanitize_faq_payload($payload) {
        $faq_candidates = array();
        foreach ((array) ($payload['faq_candidates'] ?? array()) as $item) {
            if (!is_array($item)) {
                continue;
            }
            $question = trim(wp_strip_all_tags((string) ($item['question'] ?? '')));
            $answer = trim(wp_strip_all_tags((string) ($item['answer'] ?? '')));
            $evidence = trim(wp_strip_all_tags((string) ($item['evidence_excerpt'] ?? '')));
            if ($question === '' || $answer === '') {
                continue;
            }
            $faq_candidates[] = array(
                'question' => $question,
                'answer' => $answer,
                'evidence_excerpt' => $evidence,
            );
        }

        $jsonld = self::sanitize_jsonld($payload['jsonld'] ?? array());
        $summary = sanitize_text_field((string) ($payload['summary'] ?? ''));
        if ($summary === '') {
            $summary = 'Frequently asked questions';
        }

        return array(
            'summary' => $summary,
            'faq_candidates' => array_slice($faq_candidates, 0, 5),
            'jsonld' => $jsonld,
        );
    }

    private static function sanitize_jsonld($jsonld) {
        if (!is_array($jsonld)) {
            return array();
        }
        $normalized = json_decode(wp_json_encode($jsonld), true);
        if (!is_array($normalized)) {
            return array();
        }
        $type = isset($normalized['@type']) ? (string) $normalized['@type'] : '';
        if ($type !== 'FAQPage') {
            return array();
        }
        $main_entity = $normalized['mainEntity'] ?? null;
        if (!is_array($main_entity)) {
            return array();
        }
        return $normalized;
    }

    private static function get_faq_state($post_id) {
        $enabled = get_post_meta($post_id, self::FAQ_ENABLED_META, true) === '1';
        $raw = get_post_meta($post_id, self::FAQ_DATA_META, true);
        $data = is_string($raw) && $raw !== '' ? json_decode($raw, true) : array();
        if (!is_array($data)) {
            $data = array();
        }
        $faq_candidates = is_array($data['faq_candidates'] ?? null) ? $data['faq_candidates'] : array();
        $jsonld = is_array($data['jsonld'] ?? null) ? $data['jsonld'] : null;
        $raw_source = get_post_meta($post_id, self::FAQ_SOURCE_META, true);
        $source = is_string($raw_source) && $raw_source !== '' ? json_decode($raw_source, true) : null;
        if (!is_array($source)) {
            $source = null;
        }
        return array(
            'enabled' => $enabled,
            'summary' => sanitize_text_field((string) ($data['summary'] ?? '')),
            'faq_candidates' => $faq_candidates,
            'jsonld' => $jsonld,
            'updated_at' => get_post_meta($post_id, self::FAQ_UPDATED_AT_META, true) ?: null,
            'source' => $source,
        );
    }

    private static function is_renderable_faq_state($state) {
        if (!is_array($state) || empty($state['enabled'])) {
            return false;
        }
        $faq_candidates = is_array($state['faq_candidates'] ?? null) ? $state['faq_candidates'] : array();
        if (count($faq_candidates) < 3 || count($faq_candidates) > 5) {
            return false;
        }
        return is_array($state['jsonld'] ?? null) && !empty($state['jsonld']);
    }

    private static function should_render_for_request($post) {
        if (!($post instanceof WP_Post)) {
            return false;
        }
        if (!is_singular($post->post_type)) {
            return false;
        }
        if (is_admin() || is_feed() || is_search()) {
            return false;
        }
        if (defined('REST_REQUEST') && REST_REQUEST) {
            return false;
        }
        return in_the_loop() && is_main_query();
    }

    private static function get_renderable_faq($post_id) {
        $state = self::get_faq_state($post_id);
        if (!self::is_renderable_faq_state($state)) {
            return null;
        }
        return $state;
    }

    public static function render_faq_block($content) {
        global $post;
        if (!self::should_render_for_request($post)) {
            return $content;
        }
        $state = self::get_renderable_faq($post->ID);
        if (!$state) {
            return $content;
        }

        $items_html = '';
        foreach ($state['faq_candidates'] as $item) {
            $question = esc_html((string) ($item['question'] ?? ''));
            $answer = esc_html((string) ($item['answer'] ?? ''));
            if ($question === '' || $answer === '') {
                continue;
            }
            $items_html .= '<details class="smartgeo-companion-faq__item">';
            $items_html .= '<summary>' . $question . '</summary>';
            $items_html .= '<div class="smartgeo-companion-faq__answer"><p>' . $answer . '</p></div>';
            $items_html .= '</details>';
        }
        if ($items_html === '') {
            return $content;
        }

        $summary = esc_html((string) ($state['summary'] ?? 'Frequently asked questions'));
        $html = '<section class="smartgeo-companion-faq" data-smartgeo-companion="faq">';
        $html .= '<h2>' . $summary . '</h2>';
        $html .= $items_html;
        $html .= '</section>';
        self::$rendered_faq_post_ids[$post->ID] = true;
        return $content . "\n" . $html;
    }

    public static function render_faq_jsonld() {
        if (!is_singular()) {
            return;
        }
        $post = get_queried_object();
        if (!($post instanceof WP_Post)) {
            return;
        }
        if (empty(self::$rendered_faq_post_ids[$post->ID])) {
            return;
        }
        $state = self::get_renderable_faq($post->ID);
        if (!$state || !is_array($state['jsonld']) || empty($state['jsonld'])) {
            return;
        }
        echo "\n<script type=\"application/ld+json\">" . wp_json_encode($state['jsonld'], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "</script>\n";
    }
}

SmartGEO_Companion::bootstrap();
