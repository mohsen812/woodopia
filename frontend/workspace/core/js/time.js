(function (global) {
    "use strict";

    const TIME_ZONE = "Asia/Tehran";
    const PERSIAN_LOCALE = "fa-IR-u-ca-persian-nu-arabext";
    const GREGORIAN_LOCALE = "en-US-u-ca-gregory-nu-latn";

    function toDate(value) {
        if (value instanceof Date) {
            return Number.isNaN(value.getTime()) ? null : value;
        }

        if (value === null || value === undefined || value === "") {
            return null;
        }

        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? null : date;
    }

    function getParts(date, timeZone, locale) {
        const formatter = new Intl.DateTimeFormat(locale, {
            timeZone: timeZone,
            year: "numeric",
            month: "2-digit",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
            hourCycle: "h23"
        });

        const result = {};

        formatter.formatToParts(date).forEach(function (part) {
            if (part.type !== "literal") {
                result[part.type] = Number(part.value);
            }
        });

        return result;
    }

    function formatDate(value, options) {
        const date = toDate(value);
        if (!date) return "-";

        return new Intl.DateTimeFormat(
            PERSIAN_LOCALE,
            Object.assign({
                timeZone: TIME_ZONE,
                year: "numeric",
                month: "short",
                day: "numeric"
            }, options || {})
        ).format(date);
    }

    function formatTime(value, options) {
        const date = toDate(value);
        if (!date) return "-";

        return new Intl.DateTimeFormat(
            PERSIAN_LOCALE,
            Object.assign({
                timeZone: TIME_ZONE,
                hour: "2-digit",
                minute: "2-digit",
                hourCycle: "h23"
            }, options || {})
        ).format(date);
    }

    function formatDateTime(value, options) {
        const date = toDate(value);
        if (!date) return "-";

        return new Intl.DateTimeFormat(
            PERSIAN_LOCALE,
            Object.assign({
                timeZone: TIME_ZONE,
                year: "numeric",
                month: "short",
                day: "numeric",
                hour: "2-digit",
                minute: "2-digit",
                hourCycle: "h23"
            }, options || {})
        ).format(date);
    }

    function toDateTimeLocalValue(value) {
        const date = toDate(value);
        if (!date) return "";

        const parts = getParts(date, TIME_ZONE, GREGORIAN_LOCALE);

        function pad(number) {
            return String(number).padStart(2, "0");
        }

        return (
            String(parts.year).padStart(4, "0") + "-" +
            pad(parts.month) + "-" +
            pad(parts.day) + "T" +
            pad(parts.hour) + ":" +
            pad(parts.minute)
        );
    }

    function fromDateTimeLocalValue(value) {
        if (typeof value !== "string") return null;

        const match = value.trim().match(
            /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/
        );

        if (!match) return null;

        const year = Number(match[1]);
        const month = Number(match[2]);
        const day = Number(match[3]);
        const hour = Number(match[4]);
        const minute = Number(match[5]);
        const second = Number(match[6] || 0);

        const target = Date.UTC(
            year, month - 1, day, hour, minute, second
        );

        const check = new Date(target);

        if (
            check.getUTCFullYear() !== year ||
            check.getUTCMonth() !== month - 1 ||
            check.getUTCDate() !== day ||
            check.getUTCHours() !== hour ||
            check.getUTCMinutes() !== minute ||
            check.getUTCSeconds() !== second
        ) {
            return null;
        }

        // Interpret the entered wall-clock time in Tehran,
        // independently of the visitor's browser timezone.
        let candidate = target;

        for (let i = 0; i < 4; i += 1) {
            const actual = getParts(
                new Date(candidate),
                TIME_ZONE,
                GREGORIAN_LOCALE
            );

            const representedAsUTC = Date.UTC(
                actual.year,
                actual.month - 1,
                actual.day,
                actual.hour,
                actual.minute,
                actual.second
            );

            const difference = target - representedAsUTC;

            if (difference === 0) {
                return new Date(candidate).toISOString();
            }

            candidate += difference;
        }

        const finalParts = getParts(
            new Date(candidate),
            TIME_ZONE,
            GREGORIAN_LOCALE
        );

        if (
            finalParts.year !== year ||
            finalParts.month !== month ||
            finalParts.day !== day ||
            finalParts.hour !== hour ||
            finalParts.minute !== minute ||
            finalParts.second !== second
        ) {
            return null;
        }

        return new Date(candidate).toISOString();
    }

    global.FEENETTime = Object.freeze({
        timeZone: TIME_ZONE,
        formatDate: formatDate,
        formatTime: formatTime,
        formatDateTime: formatDateTime,
        toDateTimeLocalValue: toDateTimeLocalValue,
        fromDateTimeLocalValue: fromDateTimeLocalValue
    });

})(window);
