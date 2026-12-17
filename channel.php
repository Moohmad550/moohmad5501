<?php
date_default_timezone_set('Asia/Damascus');

define('API_KEY', '9216832175:AAGzWxnSVlu-yv2aqsILqw3dKqrx4dfl3Ss');
define('ADMIN_ID', 5704987418);
define('IDBot', explode(':', API_KEY)[0]);
define('SESSION_DIR', __DIR__ . '/sessions');

$DEV_NAME = "محمد امن سيبراني";
$CHANNEL_USER = "@YourChannel"; // ضع يوزر قناتك مع @ أو آيدي مثل -1001234567890
$CHANNEL_LINK = "https://t.me/" . ltrim($CHANNEL_USER, '@');
$SUBSCRIBE_MSG = "⚠️ عذراً عزيزي، عليك الاشتراك في قناة البوت أولاً لتتمكن من استخدامه:\n{$CHANNEL_USER}";

if (!is_dir(SESSION_DIR)) {
    @mkdir(SESSION_DIR, 0755, true);
}

function bot(string $method, array $datas = []) {
    $url = 'https://api.telegram.org/bot' . API_KEY . '/' . $method;
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_POST => true,
        CURLOPT_POSTFIELDS => http_build_query($datas),
        CURLOPT_HTTPHEADER => ['Content-Type: application/x-www-form-urlencoded'],
        CURLOPT_TIMEOUT => 15,
        CURLOPT_SSL_VERIFYPEER => true,
    ]);
    $res = curl_exec($ch);
    if ($res === false) {
        curl_close($ch);
        return (object)['ok' => false, 'error' => 'Request failed'];
    }
    curl_close($ch);
    $decoded = json_decode($res);
    return is_object($decoded) ? $decoded : (object)['ok' => false, 'error' => 'Invalid JSON'];
}

function escapeMd(string $text): string {
    return str_replace(['_', '*', '`', '['], ['\_', '\*', '\`', '\['], $text);
}

function sessionFile(int $chatId): string {
    return SESSION_DIR . '/waiting_' . $chatId . '.txt';
}

function targetCacheFile(int $chatId, int $messageId): string {
    return SESSION_DIR . '/target_' . $chatId . '_' . $messageId . '.txt';
}

function isSubscribed($userId, string $channelChatId): bool {
    if ((int)$userId === ADMIN_ID || trim($channelChatId) === '' || $channelChatId === '@YourChannel') {
        return true;
    }
    $res = bot('getChatMember', [
        'chat_id' => $channelChatId,
        'user_id' => $userId
    ]);
    $status = $res->result->status ?? '';
    if (empty($res->ok)) {
        return false;
    }
    return in_array($status, ['creator', 'administrator', 'member'], true)
        || ($status === 'restricted' && !empty($res->result->is_member));
}

function sendSubscribePrompt($chatId, string $subscribeMsg, string $channelLink): void {
    $rows = [];
    if (filter_var($channelLink, FILTER_VALIDATE_URL)) {
        $rows[] = [['text' => '📢 اشترك في القناة', 'url' => $channelLink]];
    }
    $rows[] = [['text' => '✅ تحققت من الاشتراك', 'callback_data' => 'check_sub']];

    bot('sendMessage', [
        'chat_id' => $chatId,
        'text' => escapeMd($subscribeMsg),
        'parse_mode' => 'Markdown',
        'disable_web_page_preview' => 'true',
        'reply_markup' => json_encode(['inline_keyboard' => $rows], JSON_UNESCAPED_UNICODE)
    ]);
}

function normalizeTarget(string $input): ?string {
    $val = trim($input);
    if (preg_match('/^@[A-Za-z0-9_]{3,}$/', $val)) {
        return $val;
    }
    if (preg_match('/^-100\d{5,}$/', $val)) {
        return $val;
    }
    return null;
}

function startKeyboard(): string {
    return json_encode([
        'inline_keyboard' => [
            [['text' => 'كشف المعلومات', 'callback_data' => 'set_channel']],
        ]
    ], JSON_UNESCAPED_UNICODE);
}

function welcomeText(string $firstName, int $userId, string $devName): string {
    $safeName = escapeMd($firstName !== '' ? $firstName : 'مستخدم');
    $safeDev = escapeMd($devName);
    return "* أهلاً بك يا* [{$safeName}](tg://user?id={$userId})\n"
         . "*• المطور:* {$safeDev}\n"
         . "*• اضغط على زر كشف المعلومات لجلب معلومات قناتك •*\n"
         . "﹎﹎﹎﹎﹎﹎﹎﹎﹎﹎﹎﹎";
}

function showAdmins($chatId, string $target, int $messageId): void {
    $administrators = bot('getChatAdministrators', ['chat_id' => $target]);

    if (!empty($administrators->ok) && is_array($administrators->result) && count($administrators->result) > 0) {
        $list = "👮‍♂️ *قائمة الأدمنية*\n";
        foreach ($administrators->result as $adm) {
            $admName = escapeMd($adm->user->first_name ?? 'غير معروف');
            $admId = $adm->user->id ?? 0;
            $status = $adm->status ?? '';
            $badge = ($status === 'creator') ? ' 👑' : '';
            $list .= "🔹 [{$admName}](tg://user?id={$admId}){$badge}\n";
        }
    } else {
        $list = "🚫 *لا يوجد أدمنية أو البوت لا يملك صلاحية عرض القائمة*";
    }

    bot('editMessageText', [
        'chat_id' => $chatId,
        'message_id' => $messageId,
        'text' => $list,
        'parse_mode' => 'Markdown',
        'disable_web_page_preview' => 'true',
        'reply_markup' => json_encode([
            'inline_keyboard' => [
                [['text' => 'رجوع', 'callback_data' => 'Home']],
            ]
        ], JSON_UNESCAPED_UNICODE)
    ]);
}

$rawUpdate = file_get_contents('php://input');
if (!$rawUpdate) {
    exit('OK');
}

$update = json_decode($rawUpdate);
if (!is_object($update)) {
    exit('OK');
}

$chatId = null;
$messageId = null;
$text = null;
$callbackData = null;
$callbackId = null;
$firstName = 'مستخدم';
$fromId = null;

if (isset($update->message)) {
    $msg = $update->message;
    $chatId = $msg->chat->id ?? null;
    $messageId = $msg->message_id ?? null;
    $text = isset($msg->text) ? trim($msg->text) : null;
    $firstName = $msg->from->first_name ?? ($msg->chat->first_name ?? 'مستخدم');
    $fromId = $msg->from->id ?? $chatId;
} elseif (isset($update->callback_query)) {
    $cb = $update->callback_query;
    $callbackId = $cb->id ?? null;
    $callbackData = $cb->data ?? null;
    $chatId = $cb->message->chat->id ?? null;
    $messageId = $cb->message->message_id ?? null;
    $firstName = $cb->from->first_name ?? ($cb->message->chat->first_name ?? 'مستخدم');
    $fromId = $cb->from->id ?? $chatId;
}

if ($chatId === null) {
    exit('OK');
}

if ($callbackData === 'check_sub') {
    if (isSubscribed($fromId, $CHANNEL_USER)) {
        if ($callbackId !== null) {
            bot('answerCallbackQuery', [
                'callback_query_id' => $callbackId,
                'text' => 'تم التحقق من اشتراكك بنجاح',
                'show_alert' => false
            ]);
        }
        bot('editMessageText', [
            'chat_id' => $chatId,
            'message_id' => $messageId,
            'text' => welcomeText((string)$firstName, (int)$fromId, $DEV_NAME),
            'parse_mode' => 'Markdown',
            'disable_web_page_preview' => 'true',
            'reply_markup' => startKeyboard()
        ]);
    } else {
        if ($callbackId !== null) {
            bot('answerCallbackQuery', [
                'callback_query_id' => $callbackId,
                'text' => 'لم تشترك في القناة بعد!',
                'show_alert' => true
            ]);
        }
    }
    exit('OK');
}

if ($callbackId !== null) {
    bot('answerCallbackQuery', ['callback_query_id' => $callbackId]);
}

if (!isSubscribed($fromId, $CHANNEL_USER)) {
    sendSubscribePrompt($chatId, $SUBSCRIBE_MSG, $CHANNEL_LINK);
    exit('OK');
}

$sFile = sessionFile((int)$chatId);

if ($text === '/start') {
    if (file_exists($sFile)) {
        @unlink($sFile);
    }
    bot('sendMessage', [
        'chat_id' => $chatId,
        'text' => welcomeText((string)$firstName, (int)$fromId, $DEV_NAME),
        'parse_mode' => 'Markdown',
        'disable_web_page_preview' => 'true',
        'reply_markup' => startKeyboard()
    ]);
    exit('OK');
}

if ($callbackData === 'set_channel') {
    file_put_contents($sFile, 'set_channel');
    bot('editMessageText', [
        'chat_id' => $chatId,
        'message_id' => $messageId,
        'text' => "🔄 *أرسل يوزر القناة مع @ أو أرسل الآيدي*",
        'parse_mode' => 'Markdown',
        'reply_markup' => json_encode([
            'inline_keyboard' => [
                [['text' => 'إلغاء ❌', 'callback_data' => 'Home']],
            ]
        ], JSON_UNESCAPED_UNICODE)
    ]);
    exit('OK');
}

if ($text !== null && file_exists($sFile) && trim((string)file_get_contents($sFile)) === 'set_channel') {
    $target = normalizeTarget($text);
    if ($target === null) {
        bot('sendMessage', [
            'chat_id' => $chatId,
            'text' => "⚠️ *يرجى التأكد من إرسال يوزر القناة مع @ أو إدخال آيدي القناة بشكل صحيح مثل -1001234567890*",
            'parse_mode' => 'Markdown',
        ]);
        exit('OK');
    }

    $channelInfo = bot('getChat', ['chat_id' => $target]);
    if (!empty($channelInfo->ok) && isset($channelInfo->result)) {
        $res = $channelInfo->result;
        $channelTitle = escapeMd($res->title ?? 'غير متوفر');
        $channelId = $res->id ?? 'غير متوفر';
        $ownerUsername = isset($res->username) ? escapeMd('@' . $res->username) : 'غير متوفر';

        $memberCountInfo = bot('getChatMembersCount', ['chat_id' => $target]);
        $memberCount = (!empty($memberCountInfo->ok) && isset($memberCountInfo->result)) ? $memberCountInfo->result : 'غير متوفر';

        $adminCountInfo = bot('getChatAdministrators', ['chat_id' => $target]);
        $adminCount = (!empty($adminCountInfo->ok) && is_array($adminCountInfo->result)) ? count($adminCountInfo->result) : 'غير متوفر';

        $inviteLinkInfo = bot('exportChatInviteLink', ['chat_id' => $target]);
        $inviteLink = (!empty($inviteLinkInfo->ok) && !empty($inviteLinkInfo->result)) ? $inviteLinkInfo->result : 'غير متوفر';

        $sent = bot('sendMessage', [
            'chat_id' => $chatId,
            'text' => "✅ *تم العثور على المعلومات :*\n"
                    . "⌯ ⁞ *إسم القناة :* {$channelTitle}\n"
                    . "⌯ ⁞ *آيدي القناة :* `{$channelId}`\n"
                    . "⌯ ⁞ *مالك القناة :* {$ownerUsername}\n"
                    . "⌯ ⁞ *رابط الدعوة :* {$inviteLink}\n"
                    . "⌯ ⁞ *عدد الأعضاء :* {$memberCount}\n"
                    . "⌯ ⁞ *عدد المشرفين :* {$adminCount}",
            'parse_mode' => 'Markdown',
            'disable_web_page_preview' => 'true',
            'reply_markup' => json_encode([
                'inline_keyboard' => [
                    [['text' => 'عرض الأدمن', 'callback_data' => 'show_admins']],
                    [['text' => 'رجوع', 'callback_data' => 'Home']],
                ]
            ], JSON_UNESCAPED_UNICODE)
        ]);

        if (!empty($sent->ok) && isset($sent->result->message_id)) {
            file_put_contents(targetCacheFile((int)$chatId, (int)$sent->result->message_id), $target);
        }
    } else {
        bot('sendMessage', [
            'chat_id' => $chatId,
            'text' => "🚫 *اليوزر أو الآيدي غير صحيح ❌ أو البوت غير مضاف في القناة*",
            'parse_mode' => 'Markdown',
        ]);
    }

    @unlink($sFile);
    exit('OK');
}

if ($callbackData === 'show_admins' && $messageId !== null) {
    $tFile = targetCacheFile((int)$chatId, (int)$messageId);
    if (file_exists($tFile)) {
        $target = trim((string)file_get_contents($tFile));
        if ($target !== '') {
            showAdmins($chatId, $target, (int)$messageId);
        }
    }
    exit('OK');
}

if ($callbackData === 'Home') {
    if (file_exists($sFile)) {
        @unlink($sFile);
    }
    bot('editMessageText', [
        'chat_id' => $chatId,
        'message_id' => $messageId,
        'text' => welcomeText((string)$firstName, (int)$fromId, $DEV_NAME),
        'parse_mode' => 'Markdown',
        'disable_web_page_preview' => 'true',
        'reply_markup' => startKeyboard()
    ]);
    exit('OK');
}

exit('OK');
