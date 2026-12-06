// SPDX-License-Identifier: BSD-2-Clause
#include "OhosLocalization.h"
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>

// Plain C++: this library is linked by LibCore and the frontends, so it cannot use AK or LibCore itself.

namespace {

struct Catalog {
    std::string language;
    std::unordered_map<std::string, std::string> strings;
};

std::atomic<Catalog const*> s_catalog { nullptr };
std::mutex s_configure_mutex;

// Where Qt's HarmonyOS resource directory puts resfile/ (see ResourceCatalog.cpp); LADYBIRD_L10N_DIR is for host tests.
constexpr char const* catalog_directories[] {
    "/data/storage/el1/bundle/entry/resources/resfile/Lagom/ladybird/l10n",
    "/data/storage/el1/bundle/resources/resfile/Lagom/ladybird/l10n",
};
constexpr size_t maximum_catalog_size = 8 * 1024 * 1024;

// "zh-Hant", "zh-TW", "zh-HK" and "zh-MO" are written in Traditional Chinese, every other Chinese in Simplified.
char const* supported_language(std::string_view tag)
{
    std::string lowered(tag);
    for (auto& c : lowered)
        c = c == '_' ? '-' : static_cast<char>(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
    std::string_view rest = lowered;
    auto next_subtag = [&]() {
        auto end = rest.find('-');
        auto subtag = rest.substr(0, end);
        rest = end == std::string_view::npos ? std::string_view {} : rest.substr(end + 1);
        return subtag;
    };
    auto language = next_subtag();
    if (language == "en")
        return "en";
    if (language != "zh")
        return nullptr;
    auto traditional = false;
    while (!rest.empty()) {
        auto subtag = next_subtag();
        if (subtag == "hans")
            return "zh-Hans";
        if (subtag == "hant" || subtag == "tw" || subtag == "hk" || subtag == "mo")
            traditional = true;
    }
    return traditional ? "zh-Hant" : "zh-Hans";
}

// Just enough JSON for {"language": "...", "strings": {"English": "translation", ...}}; other members are skipped.
class CatalogParser {
public:
    explicit CatalogParser(std::string_view text)
        : m_text(text)
    {
    }

    bool parse(std::unordered_map<std::string, std::string>& strings)
    {
        if (!consume('{'))
            return false;
        if (consume('}'))
            return at_end();
        do {
            std::string key;
            if (!parse_string(key) || !consume(':'))
                return false;
            if (key == "strings") {
                if (!parse_strings(strings))
                    return false;
            } else if (!skip_value(0)) {
                return false;
            }
        } while (consume(','));
        return consume('}') && at_end();
    }

private:
    void skip_whitespace()
    {
        while (m_position < m_text.size() && (m_text[m_position] == ' ' || m_text[m_position] == '\n' || m_text[m_position] == '\r' || m_text[m_position] == '\t'))
            ++m_position;
    }

    bool consume(char c)
    {
        skip_whitespace();
        if (m_position < m_text.size() && m_text[m_position] == c) {
            ++m_position;
            return true;
        }
        return false;
    }

    bool at_end()
    {
        skip_whitespace();
        return m_position == m_text.size();
    }

    bool parse_hex4(unsigned& value)
    {
        if (m_position + 4 > m_text.size())
            return false;
        value = 0;
        for (int i = 0; i < 4; ++i) {
            auto c = m_text[m_position++];
            value <<= 4;
            if (c >= '0' && c <= '9')
                value |= c - '0';
            else if (c >= 'a' && c <= 'f')
                value |= c - 'a' + 10;
            else if (c >= 'A' && c <= 'F')
                value |= c - 'A' + 10;
            else
                return false;
        }
        return true;
    }

    static void append_utf8(std::string& out, unsigned code_point)
    {
        if (code_point < 0x80) {
            out += static_cast<char>(code_point);
        } else if (code_point < 0x800) {
            out += static_cast<char>(0xC0 | (code_point >> 6));
            out += static_cast<char>(0x80 | (code_point & 0x3F));
        } else if (code_point < 0x10000) {
            out += static_cast<char>(0xE0 | (code_point >> 12));
            out += static_cast<char>(0x80 | ((code_point >> 6) & 0x3F));
            out += static_cast<char>(0x80 | (code_point & 0x3F));
        } else {
            out += static_cast<char>(0xF0 | (code_point >> 18));
            out += static_cast<char>(0x80 | ((code_point >> 12) & 0x3F));
            out += static_cast<char>(0x80 | ((code_point >> 6) & 0x3F));
            out += static_cast<char>(0x80 | (code_point & 0x3F));
        }
    }

    bool parse_string(std::string& out)
    {
        if (!consume('"'))
            return false;
        while (m_position < m_text.size()) {
            auto c = m_text[m_position++];
            if (c == '"')
                return true;
            if (static_cast<unsigned char>(c) < 0x20)
                return false;
            if (c != '\\') {
                out += c;
                continue;
            }
            if (m_position == m_text.size())
                return false;
            switch (m_text[m_position++]) {
            case '"': out += '"'; break;
            case '\\': out += '\\'; break;
            case '/': out += '/'; break;
            case 'b': out += '\b'; break;
            case 'f': out += '\f'; break;
            case 'n': out += '\n'; break;
            case 'r': out += '\r'; break;
            case 't': out += '\t'; break;
            case 'u': {
                unsigned code_point = 0;
                if (!parse_hex4(code_point))
                    return false;
                if (code_point >= 0xD800 && code_point < 0xDC00) {
                    unsigned low = 0;
                    if (m_position + 2 > m_text.size() || m_text[m_position] != '\\' || m_text[m_position + 1] != 'u')
                        return false;
                    m_position += 2;
                    if (!parse_hex4(low) || low < 0xDC00 || low >= 0xE000)
                        return false;
                    code_point = 0x10000 + ((code_point - 0xD800) << 10) + (low - 0xDC00);
                } else if (code_point >= 0xDC00 && code_point < 0xE000) {
                    return false;
                }
                append_utf8(out, code_point);
                break;
            }
            default:
                return false;
            }
        }
        return false;
    }

    bool parse_strings(std::unordered_map<std::string, std::string>& strings)
    {
        if (!consume('{'))
            return false;
        if (consume('}'))
            return true;
        do {
            std::string key;
            std::string value;
            if (!parse_string(key) || !consume(':') || !parse_string(value))
                return false;
            strings.insert_or_assign(std::move(key), std::move(value));
        } while (consume(','));
        return consume('}');
    }

    bool skip_value(int depth)
    {
        if (depth > 64)
            return false;
        skip_whitespace();
        if (m_position == m_text.size())
            return false;
        auto c = m_text[m_position];
        if (c == '"') {
            std::string ignored;
            return parse_string(ignored);
        }
        if (c == '{' || c == '[') {
            auto close = c == '{' ? '}' : ']';
            ++m_position;
            if (consume(close))
                return true;
            do {
                if (c == '{') {
                    std::string ignored;
                    if (!parse_string(ignored) || !consume(':'))
                        return false;
                }
                if (!skip_value(depth + 1))
                    return false;
            } while (consume(','));
            return consume(close);
        }
        auto start = m_position;
        while (m_position < m_text.size() && m_text[m_position] && std::strchr("+-.0123456789eEtruefalsn", m_text[m_position]))
            ++m_position;
        return m_position > start;
    }

    std::string_view m_text;
    size_t m_position { 0 };
};

bool read_file(std::string const& path, std::string& contents)
{
    auto* file = std::fopen(path.c_str(), "rb");
    if (!file)
        return false;
    char buffer[16384];
    size_t read = 0;
    while ((read = std::fread(buffer, 1, sizeof(buffer), file)) > 0 && contents.size() <= maximum_catalog_size)
        contents.append(buffer, read);
    auto failed = std::ferror(file) || contents.size() > maximum_catalog_size;
    std::fclose(file);
    return !failed;
}

void load_catalog(Catalog& catalog)
{
    auto try_directory = [&](char const* directory) {
        std::string contents;
        if (!read_file(std::string(directory) + "/" + catalog.language + ".json", contents))
            return false;
        std::unordered_map<std::string, std::string> strings;
        if (!CatalogParser(contents).parse(strings))
            return false;
        catalog.strings = std::move(strings);
        return true;
    };
    if (auto const* directory = std::getenv("LADYBIRD_L10N_DIR"); directory && *directory && try_directory(directory))
        return;
    for (auto const* directory : catalog_directories) {
        if (try_directory(directory))
            return;
    }
}

}

char const* LadybirdConfigureUILanguage(char const* const* preferred, size_t count, char const* override_language)
{
    std::lock_guard lock(s_configure_mutex);
    if (auto const* catalog = s_catalog.load(std::memory_order_acquire))
        return catalog->language.c_str();
    char const* language = nullptr;
    if (override_language && *override_language)
        language = supported_language(override_language);
    for (size_t i = 0; !language && preferred && i < count; ++i) {
        if (preferred[i])
            language = supported_language(preferred[i]);
    }
    // Lives as long as the process: lookups hand out pointers into it.
    auto* catalog = new Catalog { language ? language : "en", {} };
    if (catalog->language != "en")
        load_catalog(*catalog);
    s_catalog.store(catalog, std::memory_order_release);
    return catalog->language.c_str();
}

char const* LadybirdUILanguage()
{
    auto const* catalog = s_catalog.load(std::memory_order_acquire);
    return catalog ? catalog->language.c_str() : "en";
}

char const* LadybirdLocalizeUIText(char const* text)
{
    auto const* catalog = s_catalog.load(std::memory_order_acquire);
    if (!text || !catalog || catalog->strings.empty())
        return text;
    auto translation = catalog->strings.find(text);
    return translation == catalog->strings.end() ? text : translation->second.c_str();
}

char const* LadybirdLocalizeUITextView(char const* text, size_t length, size_t* translated_length)
{
    if (translated_length)
        *translated_length = length;
    auto const* catalog = s_catalog.load(std::memory_order_acquire);
    if (!text || !catalog || catalog->strings.empty())
        return text;
    auto translation = catalog->strings.find(std::string(text, length));
    if (translation == catalog->strings.end())
        return text;
    if (translated_length)
        *translated_length = translation->second.size();
    return translation->second.c_str();
}

size_t LadybirdUITranslationCount()
{
    auto const* catalog = s_catalog.load(std::memory_order_acquire);
    return catalog ? catalog->strings.size() : 0;
}
