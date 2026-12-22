from datetime import datetime, timezone, timedelta
import json
import os
import sys
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import discord
from discord.ext import commands, tasks

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.voice_states = True

bot = commands.Bot(command_prefix="!", intents=intents)

# Хранилище корзин и подписок
bot.user_carts = {}
reminder_subscribers = set()
last_timer_message_id = None

# Часовой пояс МСК (UTC+3)
MSK = timezone(timedelta(hours=3))

# Вставьте ваш цифровой ID сюда (можно переопределить через переменную OWNER_ID в Render):
OWNER_ID = int(os.getenv("OWNER_ID", "736990837254258838"))

# ===== АКТУАЛЬНЫЕ ДАННЫЕ КОНТРАКТОВ =====
# price — выплата за 1 кг рыбы / 1 шт руды, коробки или формы.
# premium — премия за сдачу контракта (из таблицы, для информации).
FISH_CONTRACT_DATA = {
    "Дары Моря 1": {
        "activation": 2000,
        "fish": [
            # (название, кол-во на сдачу (кг), премия за контракт, цена за 1 кг)
            ("Краснопёрка", 40, 1350, 1.35),
            ("Плотва", 43, 1250, 1.25),
            ("Лещ", 64, 850, 0.85),
        ],
    },
    "Дары Моря 2": {
        "activation": 2000,
        "fish": [
            ("Серебряный карась", 66, 1090, 1.09),
            ("Коричневый сом", 70, 1030, 1.03),
            ("Вобла", 82, 900, 0.90),
        ],
    },
    "Дары Моря 3": {
        "activation": 3000,
        "fish": [
            ("Речной окунь", 122, 700, 0.70),
            ("Радужная форель", 136, 650, 0.65),
            ("Обыкновенная щука", 138, 650, 0.65),
        ],
    },
    "Дары Моря 4": {
        "activation": 4000,
        "fish": [
            ("Сазан", 165, 630, 0.63),
            ("Сом обыкновенный", 185, 560, 0.56),
            ("Зеркальный карп", 189, 550, 0.55),
        ],
    },
    "Дары Моря 5": {
        "activation": 5000,
        "fish": [
            ("Жерех", 158, 740, 0.74),
            ("Судак обыкновенный", 163, 730, 0.73),
            ("Голавль", 167, 700, 0.70),
        ],
    },
    "Дары Моря 6": {
        "activation": 6000,
        "fish": [
            ("Прибрежный басс", 204, 680, 0.68),
            ("Альбула", 193, 730, 0.73),
            ("Снук обыкновенный", 211, 640, 0.64),
        ],
    },
    "Дары Моря 7": {
        "activation": 7000,
        "fish": [
            ("Барракуда", 226, 690, 0.69),
            ("Круглый трахинот", 251, 630, 0.63),
            ("Полосатый лаврак", 213, 740, 0.74),
        ],
    },
    "Дары Моря 8": {
        "activation": 8000,
        "fish": [
            ("Красный горбыль", 269, 640, 0.64),
            ("Марлин", 243, 730, 0.73),
            ("Тёмный горбыль", 291, 610, 0.61),
        ],
    },
}

# Актуальные данные для «Металлургия 4» и «Ателье 4».
ORE_CONTRACT_DATA = {
    "name": "Металлургия 4",
    "activation": 16000,
    "items": [
        # (название, шт на человека, шт всего, премия за контракт, цена за 1 шт)
        ("Железная руда", 116, 580, 6496, 56),
        ("Серебряная руда", 70, 350, 7420, 106),
        ("Медная руда", 34, 170, 6324, 186),
        ("Оловянная руда", 13, 65, 3055, 235),
    ],
}

OTHER_CONTRACT_DATA = {
    "Корабль": {
        "display_name": "Товары с корабля",
        "activation": 12000,
        "items": [
            # (название, шт на человека, шт всего, премия за контракт, цена за 1 шт)
            ("Коробка с корабля", 30, 150, 20100, 670),
        ],
    },
    "Ателье 4": {
        "display_name": "Ателье 4",
        "activation": 8000,
        "items": [
            ("Фед Тюрма", None, 95, 100700, 1060),
        ],
    },
}

CONTRACT_NOTES = {
    "Дары Моря": "Минимальная сдача рыбы — **25 кг** за контракт (даёт +1 к повышению).",
    "Ателье 4": "Минимальная сдача формы — **15 шт** за контракт (даёт +1 к повышению).",
}

# Собираем общий справочник для меню, отчётов и подсчёта выплат.
ALL_DATA = {"Дары Моря": {}}
for _contract_name, _contract in FISH_CONTRACT_DATA.items():
    _level = _contract_name.rsplit(" ", 1)[-1]
    for _name, _qty, _premium, _price in _contract["fish"]:
        ALL_DATA["Дары Моря"][f"🐟 {_name} (ДМ-{_level})"] = {
            "price": _price,
            "contract": _contract_name,
            "qty": _qty,
            "premium": _premium,
        }

ALL_DATA[ORE_CONTRACT_DATA["name"]] = {
    f"⛏️ {_name}": {
        "price": _price,
        "contract": ORE_CONTRACT_DATA["name"],
        "qty_person": _qty_person,
        "qty_total": _qty_total,
        "premium": _premium,
    }
    for _name, _qty_person, _qty_total, _premium, _price in ORE_CONTRACT_DATA["items"]
}

for _category, _contract in OTHER_CONTRACT_DATA.items():
    _emoji = "📦" if _category == "Корабль" else "👕"
    ALL_DATA[_category] = {
        f"{_emoji} {_name}": {
            "price": _price,
            "contract": _category,
            "qty_person": _qty_person,
            "qty_total": _qty_total,
            "premium": _premium,
        }
        for _name, _qty_person, _qty_total, _premium, _price in _contract["items"]
    }

ALL_DATA["Активация контракта"] = {}
for _contract_name, _contract in FISH_CONTRACT_DATA.items():
    ALL_DATA["Активация контракта"][f"⚡ {_contract_name}"] = {
        "price": _contract["activation"]
    }
ALL_DATA["Активация контракта"][f"⚡ {ORE_CONTRACT_DATA['name']}"] = {
    "price": ORE_CONTRACT_DATA["activation"]
}
for _category, _contract in OTHER_CONTRACT_DATA.items():
    ALL_DATA["Активация контракта"][f"⚡ {_category}"] = {
        "price": _contract["activation"]
    }


# --- Вспомогательные функции для тайников ---
def get_cache_timestamps():
    now = datetime.now(MSK)
    current_hour = now.hour
    current_minute = now.minute

    if 30 <= current_minute < 45:
        end_time = now.replace(minute=45, second=0, microsecond=0)
        return int(end_time.timestamp()), True
    else:
        if current_minute >= 45:
            target_hour = current_hour + 1
            target_minute = 30
            day_offset = 0
            if target_hour >= 24:
                target_hour = 0
                day_offset = 1
        else:
            target_hour = current_hour
            target_minute = 30
            day_offset = 0

        start_time = (
                now.replace(
                    hour=target_hour, minute=target_minute, second=0, microsecond=0
                )
                + timedelta(days=day_offset)
        )
        return int(start_time.timestamp()), False


class WebStyleCacheView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="🔔 Уведомление в ЛС", style=discord.ButtonStyle.success, row=0
    )
    async def toggle_reminder(
            self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        user_id = interaction.user.id
        if user_id in reminder_subscribers:
            reminder_subscribers.remove(user_id)
            button.label = "🔔 Уведомление в ЛС"
            button.style = discord.ButtonStyle.success
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(
                "❌ Вы отписались от уведомлений в ЛС.", ephemeral=True
            )
        else:
            reminder_subscribers.add(user_id)
            button.label = "🔕 Уведомления включены"
            button.style = discord.ButtonStyle.secondary
            await interaction.response.edit_message(view=self)
            await interaction.followup.send(
                "✅ Вы подписались на уведомления о контрабанде в ЛС!",
                ephemeral=True,
            )


def generate_timers_embed_and_view():
    supply_ts, supply_active = get_cache_timestamps()

    if supply_active:
        supply_status = f"🟢 Активна (закончится <t:{supply_ts}:R>)"
    else:
        supply_status = f"⏳ Будет активна <t:{supply_ts}:R>"

    embed = discord.Embed(
        title="🚨 Мониторинг поставок контрабанды",
        description="Актуальное расписание и таймер поставок в реальном времени.",
        color=discord.Color.from_rgb(20, 20, 20),
    )

    embed.add_field(
        name="📦 Поставка контрабанды",
        value=(
            f"**Статус:** {supply_status}\n\n"
            "⏰ **График работы:** каждый час с `:30` по `:45` минут\n"
            "(с 01:30 до 23:30)"
        ),
        inline=False,
    )

    embed.set_footer(text="Majestic RP • Мониторинг поставок")
    return embed, WebStyleCacheView()


# Фоновая задача уведомлений
@tasks.loop(minutes=1, reconnect=True)
async def check_contraband_reminders():
    try:
        timestamp, is_active = get_cache_timestamps()
        current_ts = int(datetime.now(MSK).timestamp())
        time_left = timestamp - current_ts

        if not is_active and 290 <= time_left <= 310:
            for user_id in reminder_subscribers:
                try:
                    user = await bot.fetch_user(user_id)
                    await user.send(
                        "⚠️ **Внимание!** Поставка контрабанды будет активна через 5 минут!"
                    )
                except Exception as e:
                    print(
                        f"Не удалось отправить ЛС пользователю {user_id}: {e}"
                    )
    except Exception as e:
        print(f"[Ошибка фоновой задачи уведомлений]: {e}")


@check_contraband_reminders.before_loop
async def before_check_reminders():
    await bot.wait_until_ready()


# Фоновая задача автообновления таймеров
@tasks.loop(seconds=30)
async def auto_update_timers_message():
    global last_timer_message_id
    if not last_timer_message_id:
        return

    for guild in bot.guilds:
        for channel in guild.text_channels:
            try:
                msg = await channel.fetch_message(last_timer_message_id)
                if msg:
                    embed, view = generate_timers_embed_and_view()
                    await msg.edit(embed=embed, view=view)
                    return
            except discord.NotFound:
                continue
            except Exception as e:
                print(f"Ошибка автообновления тайников: {e}")


# --- Кнопки Принять/Отклонить ---
class ReportManagementView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        allowed_roles = ["Админ", "Модератор"]
        has_role = any(
            role.name in allowed_roles for role in interaction.user.roles
        )

        if (
                interaction.user.id == OWNER_ID
                or has_role
                or interaction.user.guild_permissions.administrator
        ):
            return True

        await interaction.response.send_message(
            "❌ У вас нет прав для управления отчетами!", ephemeral=True
        )
        return False

    @discord.ui.button(label="✅ Принять", style=discord.ButtonStyle.green)
    async def accept(
            self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        embed = interaction.message.embeds[0]
        # защита от двойного начисления (после рестарта кнопки снова активны)
        for f in embed.fields:
            if f.name == "Статус":
                return await interaction.response.send_message("⚠️ Этот отчёт уже обработан.", ephemeral=True)

        # --- начисляем баллы за контракт ---
        import re as _re
        worker_id = None
        worker_mention = "?"
        for f in embed.fields:
            if f.name == "Сотрудник":
                worker_mention = f.value
                m = _re.search(r"(\d{5,})", f.value)
                if m:
                    worker_id = m.group(1)
                break
        item_lines = []
        for f in embed.fields:
            if f.name == "Элементы":
                item_lines = (f.value or "").split("\n")
                break
        awarded = 0.0
        details = ""
        if worker_id and item_lines:
            awarded, details = calc_contract_points(item_lines)
            if awarded > 0:
                try:
                    adb = load_activity()
                    if worker_id not in adb:
                        # пробуем взять ник с сервера
                        nick = worker_mention
                        try:
                            mem = interaction.guild.get_member(int(worker_id))
                            if mem:
                                nick = mem.display_name
                        except Exception:
                            pass
                        adb[worker_id] = {"nick": nick, "static": "", "discord_id": int(worker_id),
                                          "seconds": 0, "manual_hours": 0.0, "manual_points": 0,
                                          "contract_points": 0, "history": []}
                    adb[worker_id].setdefault("contract_points", 0)
                    adb[worker_id]["contract_points"] = round(float(adb[worker_id]["contract_points"]) + awarded, 2)
                    adb[worker_id].setdefault("history", []).append(
                        f"{datetime.now(MSK).strftime('%d.%m %H:%M')} — контракт +{fmt_points(awarded)} от {interaction.user.mention}"
                    )
                    # не даём истории расти бесконечно (иначе файл/память пухнут и бот падает)
                    adb[worker_id]["history"] = adb[worker_id]["history"][-50:]
                    save_activity(adb)
                except Exception as e:
                    print(f"[award contract points err]: {e}")
                    awarded = 0

        embed.color = discord.Color.green()
        embed.add_field(
            name="Статус",
            value=f"✅ Одобрено: {interaction.user.mention}",
            inline=False,
        )
        if awarded > 0:
            total_now = 0
            try:
                total_now = entry_points(load_activity().get(worker_id, {}))
            except Exception:
                pass
            roman, _cname = get_contract(total_now)
            embed.add_field(
                name="⭐ Баллы",
                value=f"+{fmt_points(awarded)} баллов {worker_mention} (всего **{fmt_points(total_now)}**, контракт **{roman}** — {fmt_progress(total_now)})",
                inline=False,
            )
        elif worker_id:
            embed.add_field(name="⭐ Баллы", value="0 баллов (не recognised предметы?)", inline=False)

        await interaction.response.edit_message(embed=embed, view=self)

        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)

    @discord.ui.button(label="❌ Отклонить", style=discord.ButtonStyle.red)
    async def reject(
            self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        embed = interaction.message.embeds[0]
        for f in embed.fields:
            if f.name == "Статус":
                return await interaction.response.send_message("⚠️ Этот отчёт уже обработан.", ephemeral=True)
        embed.color = discord.Color.red()
        embed.add_field(
            name="Статус",
            value=f"❌ Отклонено: {interaction.user.mention}",
            inline=False,
        )

        await interaction.response.edit_message(embed=embed, view=self)

        for child in self.children:
            child.disabled = True
        await interaction.message.edit(view=self)


# --- Модальное окно ввода количества ---
class BatchQuantityModal(discord.ui.Modal):

    def __init__(self, selected_items):
        super().__init__(title="Введите количество")
        self.selected_items = selected_items
        self.inputs = {}
        for item in selected_items:
            text_input = discord.ui.TextInput(
                label=item[:45], placeholder="Количество", required=True
            )
            self.add_item(text_input)
            self.inputs[item] = text_input

    async def on_submit(self, interaction: discord.Interaction):
        uid = interaction.user.id
        if uid not in bot.user_carts:
            bot.user_carts[uid] = {"items": [], "total": 0}

        report_data = []
        total_sum = 0
        for item, text_input in self.inputs.items():
            try:
                qty = int(text_input.value)
                price = 0
                for cat in ALL_DATA.values():
                    if item in cat:
                        price = cat[item]["price"]
                        break

                total_sum += qty * price
                report_data.append(
                    f"{item} — {qty} шт. (Сумма: {round(qty * price, 2)})"
                )
            except ValueError:
                return await interaction.response.send_message(
                    f"Ошибка в числе для {item}!", ephemeral=True
                )

        bot.user_carts[uid]["items"] = report_data
        bot.user_carts[uid]["total"] = round(total_sum, 2)
        await interaction.response.send_message(
            "✅ Данные приняты! Теперь отправьте скриншот в чат.", ephemeral=True
        )


# --- Приватные голосовые: владелец + меню (другие не могут управлять) ---
# vc_id -> owner_id, vc_id -> view (чтобы обновлять владельца при передаче)
temp_voice_owners: dict = {}
temp_voice_views: dict = {}


def get_temp_vc(guild: discord.Guild, vc_id: int):
    vc = guild.get_channel(vc_id)
    if isinstance(vc, discord.VoiceChannel):
        return vc
    return None


def find_control_text(guild: discord.Guild, vc_id: int):
    for tc in guild.text_channels:
        try:
            if tc.topic and f"vc_id:{vc_id}" in tc.topic:
                return tc
        except Exception:
            continue
    return None


def build_room_embed(member: discord.Member, vc: discord.VoiceChannel):
    return discord.Embed(
        title="🎛️ Управление твоей комнатой",
        description=(
            f"Привет, {member.mention}! Это твоя личная комната: {vc.mention}\n\n"
            "🔒 **Закрыть/Открыть** — пускать ли новых людей\n"
            "👁 **Скрыть/Показать** — виден ли канал в списке\n"
            "✏️ **Название** — переименовать комнату\n"
            "👥 **Лимит** — слоты (0 = без лимита)\n"
            "🔇 **Мут всех** — заглушить/разглушить гостей\n"
            "👢 **Кик** — выгнать человека из комнаты\n"
            "👑 **Передать** — отдать комнату другому\n"
            "🗑 **Удалить** — удалить комнату\n\n"
            "⚠️ *Кнопки работают только у владельца комнаты.*"
        ),
        color=discord.Color.blue(),
    )


class PrivateVoiceControlView(discord.ui.View):
    """Меню комнаты. Жмут все, но управлять может ТОЛЬКО владелец."""

    def __init__(self, voice_channel_id: int, owner_id: int):
        super().__init__(timeout=None)
        self.vc_id = voice_channel_id
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "❌ Это не твоя комната! Управлять ею может только владелец.",
                ephemeral=True,
            )
            return False
        vc = get_temp_vc(interaction.guild, self.vc_id)
        if vc is None:
            await interaction.response.send_message(
                "❌ Комната уже удалена.", ephemeral=True
            )
            return False
        return True

    # --- Ряд 1: доступ ---
    @discord.ui.button(label="Закрыть", style=discord.ButtonStyle.secondary, emoji="🔒", row=0, custom_id="room_lock")
    async def toggle_lock(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = get_temp_vc(interaction.guild, self.vc_id)
        ow = vc.overwrites_for(interaction.guild.default_role)
        if ow.connect is False:
            ow.connect = None
            button.label = "Закрыть"
            button.emoji = "🔒"
            msg = "🔓 Комната открыта — заходить могут все."
        else:
            ow.connect = False
            button.label = "Открыть"
            button.emoji = "🔓"
            msg = "🔒 Комната закрыта — новые люди зайти не смогут."
        await vc.set_permissions(interaction.guild.default_role, overwrite=ow)
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(msg, ephemeral=True)

    @discord.ui.button(label="Скрыть", style=discord.ButtonStyle.secondary, emoji="👁", row=0, custom_id="room_hide")
    async def toggle_hide(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = get_temp_vc(interaction.guild, self.vc_id)
        ow = vc.overwrites_for(interaction.guild.default_role)
        if ow.view_channel is False:
            ow.view_channel = None
            button.label = "Скрыть"
            msg = "👁 Комната снова видна всем."
        else:
            ow.view_channel = False
            button.label = "Показать"
            msg = "🙈 Комната скрыта из списка для всех остальных."
        await vc.set_permissions(interaction.guild.default_role, overwrite=ow)
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(msg, ephemeral=True)

    # --- Ряд 1: название/лимит ---
    @discord.ui.button(label="Название", style=discord.ButtonStyle.primary, emoji="✏️", row=0, custom_id="room_rename")
    async def rename_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(VoiceRenameModal(self.vc_id))

    @discord.ui.button(label="Лимит", style=discord.ButtonStyle.primary, emoji="👥", row=0, custom_id="room_limit")
    async def limit_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(VoiceLimitModal(self.vc_id))

    # --- Ряд 2: модерация ---
    @discord.ui.button(label="Мут всех", style=discord.ButtonStyle.danger, emoji="🔇", row=1, custom_id="room_mute")
    async def mute_all(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = get_temp_vc(interaction.guild, self.vc_id)
        guests = [m for m in vc.members if m.id != self.owner_id]
        if not guests:
            return await interaction.response.send_message("❌ В комнате нет гостей.", ephemeral=True)
        # если хоть один не замучен — мутим всех, иначе размучиваем
        need_mute = any(not m.voice.mute for m in guests if m.voice)
        for m in guests:
            try:
                await m.edit(mute=need_mute)
            except Exception:
                continue
        await interaction.response.send_message(
            "🔇 Все гости заглушены." if need_mute else "🔊 Все гости разглушены.",
            ephemeral=True,
        )

    @discord.ui.button(label="Кик", style=discord.ButtonStyle.danger, emoji="👢", row=1, custom_id="room_kick")
    async def kick_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = get_temp_vc(interaction.guild, self.vc_id)
        targets = [m for m in vc.members if m.id != self.owner_id]
        if not targets:
            return await interaction.response.send_message("❌ Некого кикать — ты один в комнате.", ephemeral=True)
        await interaction.response.send_message(
            "Выбери, кого выгнать из голосового (отключит от канала):",
            view=KickSelectView(self.vc_id, self.owner_id, list(vc.members)),
            ephemeral=True,
        )

    @discord.ui.button(label="Передать", style=discord.ButtonStyle.success, emoji="👑", row=1, custom_id="room_transfer")
    async def transfer_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = get_temp_vc(interaction.guild, self.vc_id)
        targets = [m for m in vc.members if m.id != self.owner_id]
        if not targets:
            return await interaction.response.send_message("❌ Некому передать — ты один в комнате.", ephemeral=True)
        await interaction.response.send_message(
            "Выбери нового владельца комнаты:",
            view=TransferSelectView(self.vc_id, self.owner_id, list(vc.members)),
            ephemeral=True,
        )

    @discord.ui.button(label="Удалить", style=discord.ButtonStyle.danger, emoji="🗑", row=1, custom_id="room_delete")
    async def delete_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        vc = get_temp_vc(interaction.guild, self.vc_id)
        await interaction.response.send_message("🗑 Удаляю твою комнату...", ephemeral=True)
        try:
            tc = find_control_text(interaction.guild, self.vc_id)
            # выгоняем всех, потом удаляем
            for m in list(vc.members):
                try:
                    await m.move_to(None)
                except Exception:
                    pass
            if tc:
                try:
                    await tc.delete()
                except Exception:
                    pass
            await vc.delete()
        except Exception as e:
            await interaction.followup.send(f"❌ Ошибка: {e}", ephemeral=True)
        finally:
            temp_voice_owners.pop(self.vc_id, None)
            temp_voice_views.pop(self.vc_id, None)


class VoiceRenameModal(discord.ui.Modal):
    def __init__(self, vc_id: int):
        super().__init__(title="Новое название комнаты")
        self.vc_id = vc_id
        self.name_input = discord.ui.TextInput(
            label="Название (до 100 символов)",
            placeholder="Например: Чилим 🎧",
            max_length=100,
            required=True,
        )
        self.add_item(self.name_input)

    async def on_submit(self, interaction: discord.Interaction):
        # двойная проверка владельца (модалку можно вызвать только из меню владельца)
        view = temp_voice_views.get(self.vc_id)
        if view and interaction.user.id != view.owner_id:
            return await interaction.response.send_message("❌ Это не твоя комната!", ephemeral=True)
        vc = get_temp_vc(interaction.guild, self.vc_id)
        if vc is None:
            return await interaction.response.send_message("❌ Комната уже удалена.", ephemeral=True)
        try:
            await vc.edit(name=self.name_input.value.strip()[:100])
            await interaction.response.send_message(f"✅ Новое название: **{vc.name}**", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ У бота нет прав менять название.", ephemeral=True)


class VoiceLimitModal(discord.ui.Modal):
    def __init__(self, vc_id: int):
        super().__init__(title="Лимит комнаты")
        self.vc_id = vc_id
        self.limit_input = discord.ui.TextInput(
            label="Новый лимит (0-99, 0 = без лимита)",
            placeholder="Например: 5",
            max_length=2,
            required=True,
        )
        self.add_item(self.limit_input)

    async def on_submit(self, interaction: discord.Interaction):
        view = temp_voice_views.get(self.vc_id)
        if view and interaction.user.id != view.owner_id:
            return await interaction.response.send_message("❌ Это не твоя комната!", ephemeral=True)
        vc = get_temp_vc(interaction.guild, self.vc_id)
        if vc is None:
            return await interaction.response.send_message("❌ Комната уже удалена.", ephemeral=True)
        try:
            new_limit = int(self.limit_input.value.strip())
            if 0 <= new_limit <= 99:
                await vc.edit(user_limit=new_limit)
                await interaction.response.send_message(
                    f"✅ Лимит: **{new_limit if new_limit > 0 else 'без ограничений'}**",
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message("❌ Введи число от 0 до 99.", ephemeral=True)
        except ValueError:
            await interaction.response.send_message("❌ Введи корректное число.", ephemeral=True)


def _member_options(members, owner_id):
    opts = []
    for m in members:
        if m.id == owner_id:
            continue
        label = (m.display_name or m.name)[:100] or "Пользователь"
        try:
            desc = f"@{m.name}"[:100]
        except Exception:
            desc = None
        opts.append(discord.SelectOption(label=label, value=str(m.id), description=desc))
        if len(opts) >= 25:
            break
    if not opts:
        opts = [discord.SelectOption(label="В комнате никого нет", value="0")]
    return opts


class KickSelectView(discord.ui.View):
    def __init__(self, vc_id: int, owner_id: int, members: list):
        super().__init__(timeout=60)
        self.vc_id = vc_id
        self.owner_id = owner_id
        self.select = discord.ui.Select(
            placeholder="Выбери человека для кика...",
            min_values=1,
            max_values=1,
            options=_member_options(members, owner_id),
        )
        self.select.callback = self.on_select
        self.add_item(self.select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("❌ Это не твоя комната!", ephemeral=True)
            return False
        return True

    async def on_select(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Это не твоя комната!", ephemeral=True)
        target_id = int(self.select.values[0])
        if target_id == 0:
            return await interaction.response.send_message("❌ Некого кикать.", ephemeral=True)
        member = interaction.guild.get_member(target_id)
        vc = get_temp_vc(interaction.guild, self.vc_id)
        if member is None or vc is None:
            return await interaction.response.send_message("❌ Человек уже вышел.", ephemeral=True)
        try:
            await member.move_to(None)
            await interaction.response.send_message(f"👢 {member.mention} выгнан из комнаты.", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ У бота нет прав (нужно «Перемещать участников»).", ephemeral=True)


class TransferSelectView(discord.ui.View):
    def __init__(self, vc_id: int, owner_id: int, members: list):
        super().__init__(timeout=60)
        self.vc_id = vc_id
        self.owner_id = owner_id
        self.select = discord.ui.Select(
            placeholder="Выбери нового владельца...",
            min_values=1,
            max_values=1,
            options=_member_options(members, owner_id),
        )
        self.select.callback = self.on_select
        self.add_item(self.select)
        self._filled = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("❌ Это не твоя комната!", ephemeral=True)
            return False
        return True

    async def on_select(self, interaction: discord.Interaction):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Это не твоя комната!", ephemeral=True)
        new_id = int(self.select.values[0])
        new_owner = interaction.guild.get_member(new_id)
        vc = get_temp_vc(interaction.guild, self.vc_id)
        if new_owner is None or vc is None:
            return await interaction.response.send_message("❌ Человек уже вышел.", ephemeral=True)
        old_owner = interaction.guild.get_member(self.owner_id)
        try:
            # права на голосовой
            await vc.set_permissions(new_owner, manage_channels=True, move_members=True, mute_members=True, connect=True)
            if old_owner:
                await vc.set_permissions(old_owner, manage_channels=None, move_members=None, mute_members=None)
            # права на текстовый чат управления
            tc = find_control_text(interaction.guild, self.vc_id)
            if tc:
                await tc.set_permissions(new_owner, read_messages=True, send_messages=True, manage_messages=True)
                if old_owner:
                    await tc.set_permissions(old_owner, read_messages=False, send_messages=False)
            temp_voice_owners[self.vc_id] = new_id
            room_view = temp_voice_views.get(self.vc_id)
            if room_view:
                room_view.owner_id = new_id
            self.owner_id = new_id
            await interaction.response.send_message(f"👑 Теперь владелец комнаты — {new_owner.mention}!", ephemeral=True)
            if tc:
                try:
                    await tc.send(f"👑 Новый владелец комнаты — {new_owner.mention}!")
                except Exception:
                    pass
        except discord.Forbidden:
            await interaction.response.send_message("❌ У бота нет прав для передачи.", ephemeral=True)


# --- Меню выбора товаров и кнопка прайса / статистики ---
class ContractView(discord.ui.View):

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.select(
        placeholder="Выберите категорию...",
        options=[discord.SelectOption(label=c, value=c) for c in ALL_DATA.keys()],
    )
    async def select_cat(
            self, interaction: discord.Interaction, select: discord.ui.Select
    ):
        cat = select.values[0]
        view = discord.ui.View()

        select_items = discord.ui.Select(
            placeholder="Выберите элементы",
            min_values=1,
            max_values=len(ALL_DATA[cat]),
            options=[
                discord.SelectOption(label=item) for item in ALL_DATA[cat].keys()
            ],
        )

        async def items_callback(i: discord.Interaction):
            if cat == "Активация контракта":
                uid = i.user.id
                if uid not in bot.user_carts:
                    bot.user_carts[uid] = {"items": [], "total": 0}

                report_data = []
                total_sum = 0
                for item in select_items.values:
                    price = ALL_DATA[cat][item]["price"]
                    total_sum += price
                    report_data.append(f"{item} — 1 шт. (Сумма: {round(price, 2)})")

                bot.user_carts[uid]["items"] = report_data
                bot.user_carts[uid]["total"] = round(total_sum, 2)

                await i.response.send_message(
                    "✅ Активация выбрана! Теперь отправьте скриншот в чат.", ephemeral=True
                )
            else:
                await i.response.send_modal(
                    BatchQuantityModal(select_items.values)
                )

        select_items.callback = items_callback
        view.add_item(select_items)

        class BackButton(discord.ui.Button):

            def __init__(self):
                super().__init__(
                    label="⬅️ Назад", style=discord.ButtonStyle.danger
                )

            async def callback(self, i: discord.Interaction):
                await i.response.edit_message(
                    content="Выберите категорию контракта:", view=ContractView()
                )

        view.add_item(BackButton())

        await interaction.response.send_message(
            content=f"Категория: **{cat}**. Выберите элементы:",
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(
        label="Прайс-лист", style=discord.ButtonStyle.primary, emoji="📜", row=1
    )
    async def show_prices(
            self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.send_message(
            embeds=build_price_embeds(), ephemeral=True
        )

    @discord.ui.button(
        label="Статистика", style=discord.ButtonStyle.secondary, emoji="📊", row=1
    )
    async def show_stats_button(
            self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.defer(ephemeral=True)

        stats = {}
        channels_to_check = ["заявки-отчеты", "активация-контракта"]

        for ch_name in channels_to_check:
            chan = discord.utils.get(interaction.guild.text_channels, name=ch_name)
            if not chan:
                continue

            async for msg in chan.history(limit=200):
                if msg.embeds:
                    embed = msg.embeds[0]
                    employee_name = None
                    total_earned = 0.0

                    for field in embed.fields:
                        if field.name == "Сотрудник":
                            employee_name = field.value
                        elif "ИТОГО К ВЫПЛАТЕ" in field.name.upper():
                            try:
                                clean_val = field.value.replace("*", "").replace(" ", "").replace(",", ".")
                                total_earned = float(clean_val)
                            except ValueError:
                                pass

                    if employee_name:
                        if employee_name not in stats:
                            stats[employee_name] = {"count": 0, "total_earned": 0.0}

                        stats[employee_name]["count"] += 1
                        stats[employee_name]["total_earned"] += total_earned

        if not stats:
            return await interaction.followup.send(
                "📊 В каналах отчетов пока нет записей.", ephemeral=True
            )

        sorted_stats = sorted(stats.items(), key=lambda x: x[1]["count"], reverse=True)

        embed = discord.Embed(
            title="📊 Статистика выполнения контрактов",
            description="Автоматический подсчет по всем отчетам в каналах:",
            color=discord.Color.blue()
        )

        desc_lines = []
        for i, (emp, data) in enumerate(sorted_stats[:10], start=1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"**{i}.**"
            desc_lines.append(
                f"{medal} {emp} — Отчетов: `{data['count']}` | Заработано: `{round(data['total_earned'], 2)}`"
            )

        embed.add_field(name="🏆 Топ сотрудников", value="\n".join(desc_lines), inline=False)
        embed.set_footer(
            text=f"Запросил: {interaction.user.display_name}",
            icon_url=interaction.user.avatar.url if interaction.user.avatar else None
        )

        await interaction.followup.send(embed=embed, ephemeral=True)


async def create_private_room(member: discord.Member, category: discord.CategoryChannel):
    """Создаёт личную голосовую + текстовый чат с меню. Возвращает (vc, tc)."""
    guild = member.guild
    channel_name = f"🔊 │ {member.display_name}"

    voice_overwrites = {
        guild.default_role: discord.PermissionOverwrite(connect=True, view_channel=True),
        member: discord.PermissionOverwrite(
            manage_channels=True, move_members=True, mute_members=True, connect=True
        ),
    }

    new_vc = await guild.create_voice_channel(
        name=channel_name,
        category=category,
        overwrites=voice_overwrites,
    )

    # ставим комнату под АФК, если есть
    try:
        afk_channel = discord.utils.get(category.voice_channels, name="Афк 🛌") or next(
            (vc for vc in category.voice_channels if "афк" in vc.name.lower()), None
        )
        if afk_channel:
            await new_vc.edit(position=afk_channel.position + 1)
    except Exception:
        pass

    text_overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        member: discord.PermissionOverwrite(read_messages=True, send_messages=True, manage_messages=True),
    }
    # ник может содержать запрещённые символы — чистим для имени канала
    safe_name = "".join(c.lower() if (c.isalnum() or c in "-_") else "-" for c in member.name)[:90] or str(member.id)

    new_tc = await guild.create_text_channel(
        name=f"чат-{safe_name}",
        category=category,
        overwrites=text_overwrites,
        topic=f"vc_id:{new_vc.id} owner_id:{member.id}",
    )

    room_view = PrivateVoiceControlView(new_vc.id, member.id)
    temp_voice_owners[new_vc.id] = member.id
    temp_voice_views[new_vc.id] = room_view

    await new_tc.send(embed=build_room_embed(member, new_vc), view=room_view)
    return new_vc, new_tc


@bot.event
async def on_voice_state_update(member, before, after):
    CREATOR_CHANNEL_NAMES = {"Создать голосовой чат", "➕ Создать комнату", "➕ создать комнату"}

    # учёт активности для баллов (всегда, даже если это канал-создатель)
    try:
        if not member.bot:
            track_voice_activity(member, before, after)
    except Exception as e:
        print(f"[activity track err]: {e}")

    try:
        # 1) Зашёл в канал-создатель -> выдаём личную комнату
        if after.channel and after.channel.name in CREATOR_CHANNEL_NAMES:
            category = after.channel.category
            if category is None:
                return
            guild = member.guild
            # защита от дублей: если у него уже есть живая комната — просто переносим туда
            for vc_id, owner_id in list(temp_voice_owners.items()):
                if owner_id == member.id:
                    vc = get_temp_vc(guild, vc_id)
                    if vc is not None:
                        try:
                            await member.move_to(vc)
                        except Exception:
                            pass
                        return
            try:
                new_vc, _ = await create_private_room(member, category)
            except discord.Forbidden:
                return
            try:
                await member.move_to(new_vc)
            except Exception as e:
                print(f"[Не удалось переместить {member}]: {e}")

        # 2) Вышел из комнаты
        if before.channel and before.channel != after.channel:
            vc_id = before.channel.id
            if vc_id in temp_voice_owners:
                # обновлённый список участников берём заново с сервера
                guild = member.guild
                vc = get_temp_vc(guild, vc_id)
                if vc is None:
                    temp_voice_owners.pop(vc_id, None)
                    temp_voice_views.pop(vc_id, None)
                    return
                if len(vc.members) == 0:
                    # пустая — удаляем голос + текст
                    try:
                        tc = find_control_text(guild, vc_id)
                        if tc:
                            try:
                                await tc.delete()
                            except Exception:
                                pass
                        await vc.delete()
                    except Exception as e:
                        print(f"[Ошибка удаления каналов]: {e}")
                    finally:
                        temp_voice_owners.pop(vc_id, None)
                        temp_voice_views.pop(vc_id, None)
                else:
                    # владелец вышел, а гости остались — передаём комнату старшему по времени
                    if temp_voice_owners.get(vc_id) == member.id:
                        new_owner = vc.members[0]
                        temp_voice_owners[vc_id] = new_owner.id
                        room_view = temp_voice_views.get(vc_id)
                        if room_view:
                            room_view.owner_id = new_owner.id
                        try:
                            await vc.set_permissions(
                                new_owner,
                                manage_channels=True, move_members=True, mute_members=True, connect=True,
                            )
                            tc = find_control_text(guild, vc_id)
                            if tc:
                                await tc.set_permissions(
                                    new_owner, read_messages=True, send_messages=True, manage_messages=True
                                )
                                try:
                                    await tc.send(f"👑 Владелец вышел. Новый владелец комнаты — {new_owner.mention}!")
                                except Exception:
                                    pass
                        except Exception as e:
                            print(f"[Ошибка передачи комнаты]: {e}")
    except Exception as e:
        print(f"[Ошибка в авто-комнатах]: {e}")


# --- Логика отправки отчета ---
@bot.event
async def on_message(message):
    if message.author == bot.user:
        return
    uid = message.author.id

    if uid in bot.user_carts and message.attachments:
        data = bot.user_carts[uid]

        is_activation = False
        for item_str in data["items"]:
            item_name = item_str.split(" — ")[0]
            if item_name in ALL_DATA.get("Активация контракта", {}):
                is_activation = True
                break

        channel_name = (
            "активация-контракта" if is_activation else "заявки-отчеты"
        )
        chan = discord.utils.get(message.guild.text_channels, name=channel_name)

        if chan:
            files = [await att.to_file() for att in message.attachments]

            embed_title = (
                "⚡ Заявка на активацию контракта"
                if is_activation
                else "📋 Новый отчет"
            )
            embed = discord.Embed(
                title=embed_title, color=discord.Color.gold()
            )
            embed.add_field(
                name="Сотрудник", value=message.author.mention, inline=False
            )
            embed.add_field(
                name="Элементы", value="\n".join(data["items"]), inline=False
            )
            embed.add_field(
                name="ИТОГО К ВЫПЛАТЕ", value=f"**{data['total']}**", inline=False
            )

            embed.set_image(url=f"attachment://{files[0].filename}")

            await chan.send(embed=embed, files=files, view=ReportManagementView())

            await message.delete()
            await message.channel.send(
                "✅ Отчет со всеми скриншотами успешно отправлен!", delete_after=5
            )

            del bot.user_carts[uid]
        else:
            await message.channel.send(
                f"❌ Ошибка: Канал `{channel_name}` не найден на сервере!",
                delete_after=5,
            )

    await bot.process_commands(message)


@bot.event
async def on_command_error(ctx, error):
    # чтобы "не работает" было видно — показываем ошибку текстом
    try:
        if isinstance(error, commands.MissingRequiredArgument):
            await ctx.send(f"❌ Не хватает аргумента: `{error.param.name}`")
        elif isinstance(error, commands.BadArgument):
            await ctx.send(f"❌ Не понял аргумент. Пример: `!анкета #анкеты-база`")
        elif isinstance(error, commands.CommandNotFound):
            pass
        else:
            await ctx.send(f"❌ Ошибка команды: `{error}`")
            print(f"[command error {ctx.command}]: {error}")
    except Exception as e:
        print(f"[on_command_error fail]: {e}")


@bot.command(name="пинг")
async def ping_cmd(ctx):
    """Проверка что бот жив. Работает для всех, без прав."""
    await ctx.send(f"🏓 Понг! Я на связи. Твои роли: {', '.join(r.name for r in ctx.author.roles)}")


# --- Сторожевой таймер: не даём боту «зависнуть» мёртвым ---
# На Bothost/Render процесс иногда остаётся живым, но соединение с Discord
# умирает и панель его не перезапускает. Тогда сами выходим, чтобы хостинг
# поднял бота заново.
_watchdog_bad_since = None


@tasks.loop(minutes=1)
async def connection_watchdog():
    global _watchdog_bad_since
    try:
        ok = bot.is_ready() and not bot.is_closed() and bot.latency < 60
    except Exception:
        ok = False
    if ok:
        if _watchdog_bad_since is not None:
            print("[watchdog] связь восстановлена")
        _watchdog_bad_since = None
        return
    if _watchdog_bad_since is None:
        _watchdog_bad_since = time.time()
        print("[watchdog] нет связи с Discord — жду 5 минут")
        return
    if time.time() - _watchdog_bad_since > 300:
        print("[watchdog] 5 минут без связи — принудительный выход для перезапуска")
        try:
            sys.stdout.flush()
        except Exception:
            pass
        os._exit(1)


@connection_watchdog.before_loop
async def _before_watchdog():
    await bot.wait_until_ready()


@bot.event
async def on_disconnect():
    print("[discord] соединение потеряно, переподключаюсь…")


@bot.event
async def on_resumed():
    print("[discord] соединение восстановлено")


@bot.event
async def on_ready():
    print(f"Бот {bot.user} успешно запущен!")
    # persistent-кнопки анкеты (чтобы работали после рестарта)
    try:
        bot.add_view(AnketaPanelView())
        bot.add_view(AnketaManageView(static=""))
        bot.add_view(MyStatsView())
        bot.add_view(PointsHubView())
        bot.add_view(RoleGettingPanelView())
        bot.add_view(RulesEmbedView())
    except Exception as e:
        print(f"[add_view anketa]: {e}")
    if not check_contraband_reminders.is_running():
        check_contraband_reminders.start()
    if not auto_update_timers_message.is_running():
        auto_update_timers_message.start()
    # доски активности
    if not update_activity_boards.is_running():
        update_activity_boards.start()
    # сторожевой таймер соединения
    if not connection_watchdog.is_running():
        connection_watchdog.start()
    # подхватываем тех, кто уже сидит в войсе на момент рестарта
    try:
        now_ts = datetime.now(MSK).timestamp()
        for guild in bot.guilds:
            for vc in guild.voice_channels:
                for m in vc.members:
                    if m.bot:
                        continue
                    uid = str(m.id)
                    if uid not in voice_join_ts:
                        voice_join_ts[uid] = now_ts
                    ensure_activity_entry(uid, m.display_name)
    except Exception as e:
        print(f"[init voice activity]: {e}")


@bot.command(name="создатьгс")
async def создатьгс(ctx, *, channel_name: str = "Создать голосовой чат"):
    """Команда для админов: создаёт голосовой хаб «Зайди -> получишь свою комнату с меню».

    Как работает:
    1. Админ пишет !создатьгс (бот ставит хаб возле канала «Афк»)
    2. Игрок заходит в «Создать голосовой чат» -> бот создаёт ему комнату «🔊 │ Ник»
       + личный текст-чат с кнопками управления
    3. Кнопки жмёт только владелец комнаты, другие получают «Это не твоя комната!»
    """
    is_owner = ctx.author.id == OWNER_ID
    has_role = any(role.name in ["Админ", "Модератор"] for role in ctx.author.roles)

    if not (is_owner or has_role or ctx.author.guild_permissions.administrator):
        return await ctx.send("❌ У вас нет прав для использования этой команды!", delete_after=5)

    afk_channel = discord.utils.get(ctx.guild.voice_channels, name="Афк 🛌") or next(
        (vc for vc in ctx.guild.voice_channels if "афк" in vc.name.lower()), None)

    if not afk_channel or not afk_channel.category:
        return await ctx.send("❌ Не удалось найти голосовой канал «Афк» с привязанной категорией!", delete_after=5)

    category = afk_channel.category

    # хаб должен быть ВИДЕН всем — иначе никто в него не зайдёт
    overwrites = {
        ctx.guild.default_role: discord.PermissionOverwrite(view_channel=True, connect=True, speak=False)
    }

    try:
        exists = discord.utils.get(ctx.guild.voice_channels, name=channel_name)
        if exists:
            return await ctx.send(f"⚠️ Канал **{channel_name}** уже существует!", delete_after=5)
        new_vc = await ctx.guild.create_voice_channel(name=channel_name, category=category, overwrites=overwrites)
        await new_vc.edit(position=afk_channel.position + 1)

        await ctx.send(
            f"✅ Голосовой хаб создан: **{new_vc.mention}**\n"
            f"Зайди в него — бот выдаст тебе личную комнату с меню управления.",
            delete_after=15,
        )
        try:
            await ctx.message.delete()
        except Exception:
            pass

    except discord.Forbidden:
        await ctx.send("❌ У бота недостаточно прав! Дай ему «Управлять каналами» и «Перемещать участников».", delete_after=10)
    except Exception as e:
        await ctx.send(f"❌ Произошла ошибка: {e}", delete_after=5)


@bot.command(name="войс")
async def войс(ctx):
    """Показать твоё личное меню управления комнатой (только для владельца)."""
    # 1) ищем комнату, где ты владелец
    my_vc_id = None
    for vc_id, owner_id in temp_voice_owners.items():
        if owner_id == ctx.author.id:
            vc = get_temp_vc(ctx.guild, vc_id)
            if vc is not None:
                my_vc_id = vc_id
                break
    # 2) fallback: ты сидишь в комнате «🔊 │ ...» — проверяем, твоя ли она
    if my_vc_id is None and ctx.author.voice and ctx.author.voice.channel:
        vc = ctx.author.voice.channel
        if vc.id in temp_voice_owners and temp_voice_owners[vc.id] == ctx.author.id:
            my_vc_id = vc.id

    if my_vc_id is None:
        return await ctx.send(
            "❌ У тебя нет своей комнаты. Зайди в канал **«Создать голосовой чат»** — бот выдаст тебе комнату.",
            delete_after=10,
        )

    vc = get_temp_vc(ctx.guild, my_vc_id)
    view = temp_voice_views.get(my_vc_id)
    if view is None:
        view = PrivateVoiceControlView(my_vc_id, ctx.author.id)
        temp_voice_views[my_vc_id] = view
    await ctx.send(embed=build_room_embed(ctx.author, vc), view=view, delete_after=120)


@bot.command()
async def панель(ctx):
    is_owner = ctx.author.id == OWNER_ID
    has_role = any(
        role.name in ["Админ", "Модератор"] for role in ctx.author.roles
    )

    if (
            is_owner
            or has_role
            or ctx.author.guild_permissions.administrator
    ):
        await ctx.send("Выберите категорию контракта:", view=ContractView())
    else:
        await ctx.send(
            "❌ У вас нет прав для использования этой команды!", delete_after=5
        )


@bot.command()
async def выдатьроль(ctx, *, role_name: str):
    if ctx.author.id != OWNER_ID:
        return await ctx.send(
            "❌ У вас нет прав для выполнения этой команды!", delete_after=5
        )

    role = discord.utils.get(ctx.guild.roles, name=role_name)
    if not role:
        return await ctx.send(
            f"❌ Роль с названием **{role_name}** не найдена на сервере!",
            delete_after=5,
        )

    try:
        await ctx.author.add_roles(role)
        await ctx.send(
            f"✅ Роль **{role.name}** успешно выдана вам!", delete_after=5
        )
    except discord.Forbidden:
        await ctx.send(
            "❌ У бота недостаточно прав! Убедитесь, что роль бота в списке участников находится ВЫШЕ выдаваемой роли, и у бота есть право «Управление ролями».",
            delete_after=10,
        )


@bot.command()
async def тайники(ctx):
    global last_timer_message_id
    embed, view = generate_timers_embed_and_view()
    msg = await ctx.send(embed=embed, view=view)
    last_timer_message_id = msg.id


# --- База семьи по статикам (досье / выговоры / ЧС) ---
# На Bothost данные лежат в /app/data и surviving рестарт, локально - рядом с bot.py.
DATA_DIR = Path("/app/data") if Path("/app/data").exists() else Path(__file__).parent
FAMILY_DB_PATH = DATA_DIR / "family.json"
ANKETA_DB_PATH = DATA_DIR / "ankety.json"
ACTIVITY_DB_PATH = DATA_DIR / "activity.json"
ACTIVITY_META_PATH = DATA_DIR / "activity_meta.json"

# ===== НАСТРОЙКИ ПОД ТЕБЯ (меняй тут) =====
# Куда отправлять заполненные анкеты (ищем канал по совпадению имени, без учёта эмодзи/регистра)
ANKETA_TARGET_NAMES = ["анкеты", "досье", "заявки", "база"]  # например найдёт "📑・анкеты" или "заявки-досье"
# Каналы для досок активности (твои названия впиши сюда, поиск тоже по совпадению)
ACTIVITY_CHANNEL_NAMES = ["активность-сотрудников", "активность"]  # канал 📊・активность-сотрудников
CONTRACTS_CHANNEL_NAMES = ["контракты", "контракт"]  # канал 📑・контракты
# Курс и пороги
VOICE_SECONDS_PER_POINT = 3 * 3600  # 1 балл за 3 часа в войсе
POINTS_PER_HOUR = 1 / 3  # для совместимости (1 балл / 3 часа)
# (порог баллов, название, награда)
CONTRACT_LEVELS = [
    (50, "Контракт I", "повышение"),
    (100, "Контракт II", "повышение"),
    (150, "Контракт III", "повышение"),
    (250, "Контракт IV", "повышение"),
]
ACTIVE_MIN_HOURS = 4  # от скольки часов сотрудник считается 🟢 Активным
AUTO_BOARDS_ENABLED = False  # авто-рассылка досок в каналы ВЫКЛ — только по командам !активность / !контракты / !обновить-доски
# --- Баллы за контракты (начисляются автоматом при ✅ Принять) ---
# смысл: за каждую сданную единицу даём столько баллов
# пример: 750 железной руды * 0.06 = 45 баллов
CONTRACT_RATES_PATH = DATA_DIR / "contract_rates.json"
# Старые названия категорий -> новые (чтобы сохранённые ставки не терялись)
CONTRACT_RATES_RENAMES = {
    "Металлургия 3": "Металлургия 4",
    "Металлургия III уровень": "Металлургия 4",
    "Ателье 3": "Ателье 4",
    "Активация:⚡ Металлургия 3": "Активация:⚡ Металлургия 4",
    "Активация:⚡ Металлургия III уровень": "Активация:⚡ Металлургия 4",
    "Активация:⚡ Ателье 3": "Активация:⚡ Ателье 4",
}
# Версия формата ставок. Если в файле лежит старая версия — ставки сбрасываются
# на новые пороги (иначе старые значения перекрыли бы новую систему баллов).
CONTRACT_RATES_VERSION = 2
# Ставка = сколько баллов даётся за 1 единицу (шт/кг).
# Баллы дробные и считаются ПРОПОРЦИОНАЛЬНО (сдал меньше — получишь часть балла).
#   Рыба:    1/25 -> 25 = 1 балл
#   Ателье:  1/15 -> 15 = 1 балл
#   Корабль: 1/30 -> 30 коробок = 1 балл
DEFAULT_CONTRACT_RATES = {
    "Дары Моря": 1 / 25,        # 25 рыбы = 1 балл
    "Металлургия 4": 0.06,  # 750 руды = 45 баллов
    "Корабль": 1 / 30,          # 30 коробок = 1 балл
    "Ателье 4": 1 / 15,         # 15 = 1 балл
    "Активация контракта": 25.0,  # базовая за активацию
    # точечно для активаций (если надо разные):
    "Активация:⚡ Металлургия 4": 30.0,
    "Активация:⚡ Корабль": 25.0,
    "Активация:⚡ Ателье 4": 20.0,
}
# =========================================


def load_contract_rates():
    try:
        if CONTRACT_RATES_PATH.exists():
            data = json.loads(CONTRACT_RATES_PATH.read_text(encoding="utf-8"))
            # переносим ставки со старых названий категорий на новые
            for old, new in CONTRACT_RATES_RENAMES.items():
                if old in data:
                    data.setdefault(new, data.pop(old))
            if int(data.get("_version", 1)) < CONTRACT_RATES_VERSION:
                # старый формат (баллы за штуку вместо порогов) — сбрасываем на новые пороги
                print("[contract_rates] старые ставки -> применяю новые пороги")
                save_contract_rates(dict(DEFAULT_CONTRACT_RATES))
                return dict(DEFAULT_CONTRACT_RATES)
            # подмешиваем дефолты чтобы новые категории не терялись
            merged = dict(DEFAULT_CONTRACT_RATES)
            merged.update({k: v for k, v in data.items() if not str(k).startswith("_")})
            return merged
    except Exception as e:
        print(f"[Ошибка чтения contract_rates.json]: {e}")
    return dict(DEFAULT_CONTRACT_RATES)


def save_contract_rates(data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {k: v for k, v in data.items() if not str(k).startswith("_")}
        payload["_version"] = CONTRACT_RATES_VERSION
        CONTRACT_RATES_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Ошибка записи contract_rates.json]: {e}")


def get_rate_for_item(item_name: str, category: str) -> float:
    rates = load_contract_rates()
    if category == "Активация контракта":
        return float(rates.get(f"Активация:{item_name}", rates.get("Активация контракта", 25.0)))
    return float(rates.get(category, 0))


def fmt_money(value) -> str:
    """Красивый вывод денег: 1400 -> '1 400', 1.4 -> '1.40'."""
    try:
        v = float(value)
    except Exception:
        return "0"
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}".replace(",", " ")
    return f"{v:,.2f}".replace(",", " ")


def build_price_embeds() -> list:
    """Актуальный прайс-лист: рыба, руда/прочее, награды и активация."""
    embeds = []

    fish_embed = discord.Embed(
        title="📜 Прайс-лист • Дары Моря",
        description=(
            "Цены указаны за **1 кг**. В скобках — сколько нужно сдать по контракту.\n"
            f"⚠️ {CONTRACT_NOTES['Дары Моря']}"
        ),
        color=discord.Color.blue(),
    )
    for contract, data in FISH_CONTRACT_DATA.items():
        lines = [f"Активация: **{fmt_money(data['activation'])}**"]
        lines += [
            f"• {name} — **{fmt_money(price)}**/кг ({qty} кг)"
            for name, qty, _premium, price in data["fish"]
        ]
        fish_embed.add_field(name=contract, value="\n".join(lines), inline=False)
    embeds.append(fish_embed)

    other_embed = discord.Embed(
        title="📜 Прайс-лист • Руда, корабль, ателье",
        description="Цены указаны за **1 шт**.",
        color=discord.Color.blue(),
    )
    ore_lines = []
    for name, qty_person, qty_total, _premium, price in ORE_CONTRACT_DATA["items"]:
        ore_lines.append(
            f"• {name} — **{fmt_money(price)}**/шт "
            f"({qty_person} шт на чел. • {qty_total} всего)"
        )
    other_embed.add_field(
        name=(
            f"{ORE_CONTRACT_DATA['name']} • "
            f"активация {fmt_money(ORE_CONTRACT_DATA['activation'])}"
        ),
        value="\n".join(ore_lines),
        inline=False,
    )

    for category, data in OTHER_CONTRACT_DATA.items():
        lines = [f"Активация: **{fmt_money(data['activation'])}**"]
        for name, qty_person, qty_total, _premium, price in data["items"]:
            qty_text = f"{qty_total} всего"
            if qty_person:
                qty_text = f"{qty_person} шт на чел. • {qty_text}"
            lines.append(f"• {name} — **{fmt_money(price)}**/шт ({qty_text})")
        other_embed.add_field(
            name=data["display_name"], value="\n".join(lines), inline=False
        )

    other_embed.add_field(
        name="⚠️ Минимальная сдача",
        value=CONTRACT_NOTES["Ателье 4"],
        inline=False,
    )
    embeds.append(other_embed)

    info_embed = discord.Embed(
        title="⚡ Активация контрактов",
        color=discord.Color.gold(),
    )
    info_embed.add_field(
        name="Стоимость активации",
        value="\n".join(
            f"• {name.replace('⚡ ', '')} — **{fmt_money(data['price'])}**"
            for name, data in ALL_DATA["Активация контракта"].items()
        ),
        inline=False,
    )
    info_embed.set_footer(text="Прайс-лист v4 • награды убраны, данные контрактов")
    embeds.append(info_embed)

    return embeds


def fmt_points(value) -> str:
    """Красивый вывод баллов: 3 -> '3', 1.46 -> '1.46', 0.5 -> '0.5'."""
    try:
        v = round(float(value), 2)
    except Exception:
        return "0"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


def points_threshold_text(rate) -> str:
    """Ставку вида 1/25 превращает в читаемое '25 шт = 1 балл'."""
    try:
        rate = float(rate)
    except Exception:
        return "—"
    if rate <= 0:
        return "—"
    if rate >= 1:
        return f"1 шт = {fmt_points(rate)} баллов"
    return f"{fmt_points(1 / rate)} шт = 1 балл"


def find_category_for_item(item_name: str):
    for cat, items in ALL_DATA.items():
        if item_name in items:
            return cat
    return None


def calc_contract_points(item_lines: list) -> tuple:
    """Считает баллы по строкам 'Предмет — N шт. (Сумма: ...)'.
    Баллы дробные и пропорциональные (25 рыбы = 1 балл, 15 ателье = 1 балл,
    30 коробок = 1 балл). Возвращает (total_points: float, details: str)."""
    total = 0.0
    det = []
    for line in item_lines:
        try:
            if " — " not in line:
                continue
            item_part, rest = line.split(" — ", 1)
            item_part = item_part.strip()
            qty = float(rest.strip().split()[0].replace(",", "."))
            cat = find_category_for_item(item_part)
            if not cat:
                continue
            rate = get_rate_for_item(item_part, cat)
            pts = qty * rate
            total += pts
            det.append(f"{item_part} x{fmt_points(qty)} = {fmt_points(pts)}")
        except Exception:
            continue
    return round(total, 2), "; ".join(det)


def load_family():
    try:
        if FAMILY_DB_PATH.exists():
            return json.loads(FAMILY_DB_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[Ошибка чтения family.json]: {e}")
    return {}


def save_family(data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        FAMILY_DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Ошибка записи family.json]: {e}")


def is_officer(ctx):
    if ctx.author.id == OWNER_ID or ctx.author.guild_permissions.administrator:
        return True
    return any(r.name in ["Админ", "Модератор"] for r in ctx.author.roles)


@bot.command(name="добавить")
async def добавить(ctx, статик: str, nick: str = "Не указан", member: discord.Member = None, *, rank: str = "Новичок"):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_family()
    if статик in db and not db[статик].get("blacklist", False):
        return await ctx.send(f"⚠️ Статик `{статик}` уже в базе. Смотри `!досье {статик}`", delete_after=10)
    db[статик] = {
        "nick": nick,
        "discord_id": member.id if member else None,
        "discord_mention": member.mention if member else "—",
        "rank": rank,
        "warnings": [],
        "blacklist": False,
        "blacklist_reason": "",
        "added_by": ctx.author.mention,
        "added_at": datetime.now(MSK).strftime("%d.%m.%Y"),
    }
    save_family(db)
    await ctx.send(f"✅ Добавлен `{nick}` | статик `{статик}` | ранг `{rank}`")


@bot.command(name="досье")
async def досье(ctx, статик: str):
    db = load_family()
    if статик not in db:
        return await ctx.send(f"❌ Статик `{статик}` не найден. Добавь через `!добавить {статик} Ник_RP`", delete_after=10)
    d = db[статик]
    color = discord.Color.red() if d.get("blacklist") else discord.Color.blue()
    e = discord.Embed(title=f"📁 Досье: {d.get('nick')} | {статик}", color=color)
    e.add_field(name="Discord", value=d.get("discord_mention", "—"), inline=True)
    e.add_field(name="Ранг", value=d.get("rank", "—"), inline=True)
    e.add_field(name="Добавлен", value=f"{d.get('added_at','—')} ({d.get('added_by','—')})", inline=False)
    warns = d.get("warnings", [])
    e.add_field(name=f"⚠️ Выговоры ({len(warns)})", value="\n".join(f"{i+1}. {w}" for i, w in enumerate(warns[-5:])) or "Нет", inline=False)
    if d.get("blacklist"):
        e.add_field(name="⛔ В ЧС", value=d.get("blacklist_reason", "да"), inline=False)
    else:
        e.add_field(name="Статус", value="✅ Активен", inline=False)
    await ctx.send(embed=e)


@bot.command(name="выговор")
async def выговор(ctx, статик: str, *, причина: str):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_family()
    if статик not in db:
        return await ctx.send(f"❌ Статик `{статик}` не найден.", delete_after=5)
    db[статик].setdefault("warnings", []).append(f"{datetime.now(MSK).strftime('%d.%m')} — {причина} ({ctx.author.mention})")
    save_family(db)
    await ctx.send(f"⚠️ Выговор записан `{db[статик]['nick']}` ({статик}). Всего: {len(db[статик]['warnings'])}")


@bot.command(name="ранг")
async def ранг(ctx, статик: str, *, новый_ранг: str):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_family()
    if статик not in db:
        return await ctx.send(f"❌ Статик `{статик}` не найден.", delete_after=5)
    db[статик]["rank"] = новый_ранг
    save_family(db)
    await ctx.send(f"✅ `{db[статик]['nick']}` ({статик}) теперь `{новый_ранг}`")


@bot.command(name="чс")
async def чс(ctx, статик: str, *, причина: str = "без причины"):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_family()
    if статик not in db:
        db[статик] = {"nick": "Неизвестен", "discord_mention": "—", "rank": "—", "warnings": [], "added_by": ctx.author.mention, "added_at": datetime.now(MSK).strftime("%d.%m.%Y")}
    db[статик]["blacklist"] = True
    db[статик]["blacklist_reason"] = f"{причина} ({ctx.author.mention})"
    save_family(db)
    await ctx.send(f"⛔ Статик `{статик}` внесён в ЧС.")


@bot.command(name="снятьчс")
async def снятьчс(ctx, статик: str):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_family()
    if статик not in db:
        return await ctx.send(f"❌ Статик `{статик}` не найден.", delete_after=5)
    db[статик]["blacklist"] = False
    db[статик]["blacklist_reason"] = ""
    save_family(db)
    await ctx.send(f"✅ Статик `{статик}` убран из ЧС.")


@bot.command(name="состав")
async def состав(ctx):
    db = load_family()
    if not db:
        return await ctx.send("📋 База пуста. Добавь через `!добавить статик Ник`", delete_after=10)
    lines = []
    for s, d in sorted(db.items()):
        mark = "⛔" if d.get("blacklist") else "✅"
        lines.append(f"{mark} `{s}` — {d.get('nick')} | {d.get('rank')} | выг: {len(d.get('warnings', []))}")
    e = discord.Embed(title=f"📋 Состав семьи ({len(db)})", description="\n".join(lines[:30]), color=discord.Color.blue())
    if len(lines) > 30:
        e.set_footer(text=f"Показаны первые 30 из {len(lines)}")
    await ctx.send(embed=e)


# ============================================================
# --- АНКЕТЫ: база Имя/Фамилия/Телефон/Карта через кнопку ---
# ============================================================
def load_ankety():
    try:
        if ANKETA_DB_PATH.exists():
            return json.loads(ANKETA_DB_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[Ошибка чтения ankety.json]: {e}")
    return {}


def save_ankety(data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ANKETA_DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Ошибка записи ankety.json]: {e}")


def find_channel_fuzzy(guild: discord.Guild, names: list):
    """Ищет текстовый канал по вхождению имени (игнорирует эмодзи/регистр/‐/_)."""
    import re

    def norm(s: str):
        s = s.lower()
        s = re.sub(r"[^a-zа-я0-9]+", "", s)
        return s

    norm_targets = [norm(n) for n in names]
    for ch in guild.text_channels:
        nc = norm(ch.name)
        for t in norm_targets:
            if t and t in nc:
                return ch
    return None


class AnketaModal(discord.ui.Modal):
    def __init__(self):
        super().__init__(title="Анкета сотрудника")
        # Discord разрешает максимум 5 полей — поэтому РП-ник (Имя Фамилия) одним полем
        self.static_input = discord.ui.TextInput(label="Статик", placeholder="Например: 12345", max_length=20, required=True)
        self.rp_nick_input = discord.ui.TextInput(label="Имя и Фамилия (РП-ник)", placeholder="Например: Sasha Reval", max_length=60, required=True)
        self.real_name_input = discord.ui.TextInput(label="Имя в реальной жизни", placeholder="Например: Саша", max_length=50, required=True)
        self.phone_input = discord.ui.TextInput(label="Телефон", placeholder="Например: 79998887766", max_length=30, required=True)
        self.card_input = discord.ui.TextInput(label="Карта", placeholder="Номер карты / банка", max_length=50, required=True)
        self.add_item(self.static_input)
        self.add_item(self.rp_nick_input)
        self.add_item(self.real_name_input)
        self.add_item(self.phone_input)
        self.add_item(self.card_input)

    async def on_submit(self, interaction: discord.Interaction):
        # СРАЗУ подтверждаем interaction, чтобы Discord не выдал «не ответило вовремя»
        await interaction.response.defer(ephemeral=True, thinking=True)
        static = self.static_input.value.strip()
        rp_nick = self.rp_nick_input.value.strip()
        real = self.real_name_input.value.strip()
        phone = self.phone_input.value.strip()
        card = self.card_input.value.strip()

        # разбиваем РП-ник на имя и фамилию (для старых полей базы/досье)
        parts = rp_nick.split(maxsplit=1)
        first = parts[0] if parts else rp_nick
        last = parts[1] if len(parts) > 1 else ""

        # новый ник в Discord: "Sasha Reval | Саша"
        new_nick = f"{rp_nick} | {real}"
        nick_note = ""
        try:
            await interaction.user.edit(nick=new_nick)
            nick_note = f"\n👤 Ник в Discord изменён: **{new_nick}**"
        except discord.Forbidden:
            nick_note = "\n⚠️ Не смог изменить ник — дай боту право «Изменение ников участников»."
        except Exception as e:
            nick_note = f"\n⚠️ Не смог изменить ник: {e}"

        db = load_ankety()
        db[static] = {
            "static": static,
            "first_name": first,
            "last_name": last,
            "rp_nick": rp_nick,
            "real_name": real,
            "phone": phone,
            "card": card,
            "discord_id": interaction.user.id,
            "discord_mention": interaction.user.mention,
            "nick": new_nick,
            "status": "на рассмотрении",
            "created_at": datetime.now(MSK).strftime("%d.%m.%Y %H:%M"),
        }
        save_ankety(db)

        # подтягиваем часы/баллы если уже есть активность
        ensure_activity_entry(str(interaction.user.id), interaction.user.display_name, static)

        target = get_anketa_target(interaction.guild)
        embed = discord.Embed(title="📝 Новая анкета", color=discord.Color.gold())
        embed.add_field(name="Статик", value=f"`{static}`", inline=True)
        embed.add_field(name="Discord", value=interaction.user.mention, inline=True)
        embed.add_field(name="РП-ник", value=rp_nick, inline=True)
        embed.add_field(name="Имя в реальной жизни", value=real, inline=True)
        embed.add_field(name="Телефон", value=f"`{phone}`", inline=False)
        embed.add_field(name="Карта", value=f"`{card}`", inline=False)
        embed.set_footer(text=f"Заполнено: {db[static]['created_at']}")

        if target:
            try:
                await target.send(embed=embed, view=AnketaManageView(static))
                await interaction.followup.send(
                    f"✅ Анкета отправлена в канал {target.mention}!\n"
                    "Дождись проверки администрации — тебе придёт уведомление в ЛС, когда её одобрят."
                    f"{nick_note}",
                    ephemeral=True,
                )
            except Exception as e:
                print(f"[anketa send err]: {e}")
                await interaction.followup.send(
                    "⚠️ Анкета сохранена в базу, но не удалось отправить её в канал проверки "
                    "(проверь права бота в этом канале).",
                    ephemeral=True,
                )
        else:
            # если канал не найден — показываем админам прямо тут + подсказка
            await interaction.followup.send(
                "✅ Анкета сохранена в базу, но канал для анкет не найден!\n"
                f"Создай канал со словом из списка {ANKETA_TARGET_NAMES} или поменяй ANKETA_TARGET_NAMES в bot.py",
                ephemeral=True,
            )
            try:
                await interaction.followup.send(embed=embed, ephemeral=True)
            except Exception:
                pass


class AnketaPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="📝 Заполнить анкету", style=discord.ButtonStyle.primary, custom_id="anketa_open")
    async def open_anketa(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(AnketaModal())


class RejectReasonModal(discord.ui.Modal):
    """Окно с причиной отказа — причина отправится пользователю в ЛС."""

    def __init__(self, static: str, message: discord.Message = None):
        super().__init__(title="Причина отказа")
        self.static = static
        self._message = message
        self.reason_input = discord.ui.TextInput(
            label="Причина отказа",
            placeholder="Например: неправильно заполнили данные",
            style=discord.TextStyle.paragraph,
            max_length=500,
            required=True,
        )
        self.add_item(self.reason_input)

    async def on_submit(self, interaction: discord.Interaction):
        # СРАЗУ подтверждаем interaction
        await interaction.response.defer(ephemeral=True, thinking=True)
        reason = self.reason_input.value.strip()
        static = self.static
        adb = load_ankety()
        entry = adb.get(static)
        if not entry:
            return await interaction.followup.send(
                f"❌ Анкета `{static}` не найдена в базе.", ephemeral=True
            )

        adb[static]["status"] = f"❌ Отклонено ({interaction.user.mention}): {reason}"
        adb[static]["reject_reason"] = reason
        save_ankety(adb)

        discord_id = entry.get("discord_id")
        member = interaction.guild.get_member(discord_id) if discord_id else None
        sent_dm = False
        if member:
            try:
                await member.send(
                    "❌ **Твоя анкета отклонена.**\n"
                    f"**Причина:** {reason}\n\n"
                    "Исправь данные и отправь анкету заново через кнопку «📝 Заполнить базу»."
                )
                sent_dm = True
            except Exception:
                pass

        # обновляем сообщение с анкетой в канале проверки
        msg = getattr(interaction, "message", None) or self._message
        if msg and getattr(msg, "embeds", None):
            embed = msg.embeds[0]
            embed.color = discord.Color.red()
            embed.add_field(
                name="Статус",
                value=f"❌ Отклонено: {interaction.user.mention}\n**Причина:** {reason}",
                inline=False,
            )
            try:
                await msg.edit(embed=embed, view=None)
            except Exception:
                pass

        note = "" if sent_dm else " (не удалось отправить ЛС — возможно, у пользователя закрыты личные сообщения)"
        await interaction.followup.send(
            f"✅ Причина отправлена пользователю.{note}", ephemeral=True
        )


class AnketaManageView(discord.ui.View):
    def __init__(self, static: str = ""):
        super().__init__(timeout=None)
        self.static = static

    def _extract_static(self, interaction: discord.Interaction) -> str:
        static = self.static
        # если custom_id общий (после рестарта) — достаём статик из эмбеда
        if not static and interaction.message.embeds:
            for f in interaction.message.embeds[0].fields:
                if f.name == "Статик":
                    static = f.value.replace("`", "").strip()
                    break
        return static

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == OWNER_ID or interaction.user.guild_permissions.administrator:
            return True
        if any(r.name in ["Админ", "Модератор"] for r in getattr(interaction.user, "roles", [])):
            return True
        await interaction.response.send_message("❌ Только для Админ/Модератор.", ephemeral=True)
        return False

    @discord.ui.button(label="✅ Выдать роль", style=discord.ButtonStyle.green, custom_id="anketa_accept")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button):
        # СРАЗУ подтверждаем interaction (иначе при выдаче роли/ЛС будет таймаут)
        await interaction.response.defer()
        static = self._extract_static(interaction)
        adb = load_ankety()
        entry = adb.get(static)
        if not entry:
            return await interaction.followup.send(
                f"❌ Анкета `{static}` не найдена в базе.", ephemeral=True
            )
        if str(entry.get("status", "")).startswith("✅"):
            return await interaction.followup.send(
                "⚠️ По этой анкете уже выдана роль.", ephemeral=True
            )

        discord_id = entry.get("discord_id")
        member = interaction.guild.get_member(discord_id) if discord_id else None
        role = find_role_to_give(interaction.guild)
        if member and role:
            try:
                await member.add_roles(role)
                role_text = f"роль **{role.name}** выдана"
            except discord.Forbidden:
                role_text = "не удалось выдать роль (проверь права бота и позицию роли)"
        elif member is None:
            role_text = "участник не найден на сервере"
        else:
            role_text = "роль для выдачи не настроена (ROLE_TO_GIVE_NAMES в bot.py)"

        adb[static]["status"] = f"✅ Принято ({interaction.user.mention})"
        save_ankety(adb)

        # автоматически добавляем в family.json чтобы !досье работало
        fdb = load_family()
        a = adb[static]
        if static not in fdb:
            fdb[static] = {
                "nick": a.get("nick", f"{a.get('first_name','')} {a.get('last_name','')}"),
                "discord_id": a.get("discord_id"),
                "discord_mention": a.get("discord_mention", "—"),
                "rank": "Новичок",
                "warnings": [],
                "blacklist": False,
                "blacklist_reason": "",
                "added_by": interaction.user.mention,
                "added_at": datetime.now(MSK).strftime("%d.%m.%Y"),
                "first_name": a.get("first_name", ""),
                "last_name": a.get("last_name", ""),
                "phone": a.get("phone", ""),
                "card": a.get("card", ""),
                "rp_nick": a.get("rp_nick", a.get("nick", "")),
                "real_name": a.get("real_name", ""),
            }
        else:
            fdb[static].update({
                "first_name": a.get("first_name", ""),
                "last_name": a.get("last_name", ""),
                "phone": a.get("phone", ""),
                "card": a.get("card", ""),
                "rp_nick": a.get("rp_nick", a.get("nick", "")),
                "real_name": a.get("real_name", ""),
            })
        save_family(fdb)

        if member:
            try:
                await member.send(
                    f"✅ Твоя анкета одобрена! {role_text.capitalize()}.\n"
                    "Теперь можешь установить ник и получить доступы в канале «получение-ролей»."
                )
            except Exception:
                pass

        embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
        if embed:
            embed.color = discord.Color.green()
            embed.add_field(name="Статус", value=f"✅ Выдано: {interaction.user.mention} ({role_text})", inline=False)
            try:
                await interaction.message.edit(embed=embed, view=None)
            except Exception:
                pass
            await interaction.followup.send(f"✅ Роль выдана ({role_text}).", ephemeral=True)
        else:
            await interaction.followup.send(f"✅ Анкета `{static}` одобрена ({role_text}).", ephemeral=True)

    @discord.ui.button(label="❌ Отклонить", style=discord.ButtonStyle.red, custom_id="anketa_reject")
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button):
        static = self._extract_static(interaction)
        adb = load_ankety()
        entry = adb.get(static)
        if not entry:
            return await interaction.response.send_message(
                f"❌ Анкета `{static}` не найдена в базе.", ephemeral=True
            )
        if str(entry.get("status", "")).startswith("❌"):
            return await interaction.response.send_message(
                "⚠️ По этой анкете уже отказано.", ephemeral=True
            )
        # открываем окно, где админ пишет причину отказа
        await interaction.response.send_modal(RejectReasonModal(static, interaction.message))


@bot.command(name="анкета")
async def anketa_panel(ctx, target: discord.TextChannel = None):
    """Поставить кнопку-базу. Пример: !анкета #анкеты-база"""
    if not is_officer(ctx):
        roles = ", ".join(r.name for r in ctx.author.roles)
        return await ctx.send(
            f"❌ Только для Админ/Модератор.\nТвой ID: `{ctx.author.id}` (OWNER_ID в коде: `{OWNER_ID}`)\nТвои роли: {roles}\nДай себе роль **Админ** или поменяй OWNER_ID."
        )
    # если указали канал — запоминаем как "другой чат куда летят данные"
    if target is not None:
        meta = load_activity_meta()
        meta[f"{ctx.guild.id}_anketa_channel"] = target.id
        save_activity_meta(meta)
    dest = target or get_anketa_target(ctx.guild)
    dest_text = dest.mention if dest else f"не найден (создай канал со словом {ANKETA_TARGET_NAMES} или укажи: `!анкета #канал`)"
    e = discord.Embed(
        title="📝 База данных сотрудников",
        description=(
            "Нажми кнопку ниже и заполни:\n"
            "• **Статик**\n• **Имя**\n• **Фамилия**\n• **Телефон**\n• **Карта**\n\n"
            f"Данные сохранятся в базу и отправятся в чат: {dest_text}"
        ),
        color=discord.Color.blue(),
    )
    await ctx.send(embed=e, view=AnketaPanelView())
    # пример как это будет выглядеть в другом чате
    await ctx.send(embed=build_anketa_example_embed(dest.mention if dest else "—"))


@bot.command(name="анкета-куда", aliases=["роли-канал", "роликанал", "канал-ролей", "канал-анкет", "анкеты-канал"])
async def anketa_where(ctx, target: discord.TextChannel = None):
    """Отдельный канал для показа анкет и выдачи ролей (кнопки Выдать/Отказать).

    Можно без аргумента — тогда берётся текущий канал.
    Пример: !роли-канал #заявки-на-роли  или просто  !роли-канал
    """
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    target = target or ctx.channel
    meta = load_activity_meta()
    meta[f"{ctx.guild.id}_anketa_channel"] = target.id
    save_activity_meta(meta)
    await ctx.send(
        f"✅ Теперь анкеты приходят в {target.mention}, и там же админы жмут "
        "«✅ Выдать роль» / «❌ Отклонить»."
    )
    await ctx.send(embed=build_anketa_example_embed(target.mention))


@bot.command(name="анкеты")
async def ankety_list(ctx):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_ankety()
    if not db:
        return await ctx.send("📋 Анкет пока нет.", delete_after=10)
    lines = []
    for i, (s, a) in enumerate(sorted(db.items()), start=1):
        lines.append(
            f"**{i}.** `{s}` — {a.get('first_name','?')} {a.get('last_name','?')} | ☎ `{a.get('phone','—')}` | 💳 `{a.get('card','—')}` | {a.get('discord_mention','—')} | {a.get('status','—')}"
        )
    view = SimplePagesView(f"📋 Анкеты ({len(lines)})", lines, per_page=10)
    await ctx.send(embed=view.make_embed(), view=view)


@bot.command(name="найти-анкету")
async def anketa_find(ctx, static: str):
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_ankety()
    if static not in db:
        return await ctx.send(f"❌ Анкета со статиком `{static}` не найдена.", delete_after=10)
    a = db[static]
    e = discord.Embed(title=f"📁 Анкета: {a.get('first_name')} {a.get('last_name')} | {static}", color=discord.Color.blue())
    e.add_field(name="Discord", value=a.get("discord_mention", "—"), inline=True)
    e.add_field(name="Статус", value=a.get("status", "—"), inline=True)
    e.add_field(name="Имя", value=a.get("first_name", "—"), inline=True)
    e.add_field(name="Фамилия", value=a.get("last_name", "—"), inline=True)
    e.add_field(name="Телефон", value=f"`{a.get('phone','—')}`", inline=False)
    e.add_field(name="Карта", value=f"`{a.get('card','—')}`", inline=False)
    await ctx.send(embed=e)


# ============================================================
# --- АКТИВНОСТЬ / БАЛЛЫ / КОНТРАКТЫ ---
# ============================================================
voice_join_ts: dict = {}


def load_activity():
    try:
        if ACTIVITY_DB_PATH.exists():
            return json.loads(ACTIVITY_DB_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[Ошибка чтения activity.json]: {e}")
    return {}


def save_activity(data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ACTIVITY_DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Ошибка записи activity.json]: {e}")


def load_activity_meta():
    try:
        if ACTIVITY_META_PATH.exists():
            return json.loads(ACTIVITY_META_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def save_activity_meta(data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        ACTIVITY_META_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Ошибка записи activity_meta.json]: {e}")


def ensure_activity_entry(discord_id: str, nick: str = "?", static: str = ""):
    db = load_activity()
    if discord_id not in db:
        db[discord_id] = {
            "nick": nick, "static": static, "discord_id": int(discord_id) if discord_id.isdigit() else None,
            "seconds": 0, "manual_hours": 0.0, "manual_points": 0, "contract_points": 0, "history": [],
        }
        save_activity(db)
    else:
        upd = False
        if nick and db[discord_id].get("nick") != nick:
            db[discord_id]["nick"] = nick
            upd = True
        if static and not db[discord_id].get("static"):
            db[discord_id]["static"] = static
            upd = True
        if upd:
            save_activity(db)
    return db.get(discord_id)


def entry_hours(entry: dict) -> float:
    return round(entry.get("seconds", 0) / 3600 + float(entry.get("manual_hours", 0)), 2)


def entry_voice_points(entry: dict) -> int:
    """Баллы только за войс: 1 балл за каждые 3 часа (точно, без ошибок округления)."""
    try:
        total_sec = int(entry.get("seconds", 0)) + int(float(entry.get("manual_hours", 0)) * 3600)
    except Exception:
        total_sec = int(entry.get("seconds", 0))
    # если баллы обнуляли — войс-баллы считаем только с момента обнуления
    try:
        total_sec = max(0, total_sec - int(entry.get("points_offset_sec", 0) or 0))
    except Exception:
        pass
    return total_sec // VOICE_SECONDS_PER_POINT


def entry_points(entry: dict) -> float:
    return round(
        entry_voice_points(entry)
        + float(entry.get("manual_points", 0))
        + float(entry.get("contract_points", 0)),
        2,
    )


def fmt_hm(hours: float = None, seconds: int = None) -> str:
    """Время по-человечески: 0.01 ч -> '1 мин', 1.5 -> '1 ч 30 мин', 8.0 -> '8 ч'."""
    try:
        total_min = int(round((seconds / 60))) if seconds is not None else int(round(float(hours) * 60))
    except Exception:
        total_min = 0
    if total_min < 1:
        return "меньше минуты"
    h, m = divmod(total_min, 60)
    if h <= 0:
        return f"{m} мин"
    if m <= 0:
        return f"{h} ч"
    return f"{h} ч {m} мин"


def voice_progress_text(total_sec: int) -> str:
    """Сколько осталось сидеть до +1 балла за войс."""
    done = int(total_sec) % VOICE_SECONDS_PER_POINT
    left = VOICE_SECONDS_PER_POINT - done
    if done == 0 and int(total_sec) > 0:
        return "есть +1 балл, следующий через 3 ч"
    return f"до +1 балла за войс: {fmt_hm(seconds=left)} (сидишь {fmt_hm(seconds=done)} из 3 ч)"


def get_contract(points: int):
    """Возвращает (римская цифра или '—', полное название)."""
    cur_roman, cur_name = "—", "—"
    for need, name, _reward in sorted(CONTRACT_LEVELS):
        if points >= need:
            parts = name.split(maxsplit=1)
            cur_roman = parts[1] if len(parts) > 1 else name
            cur_name = name
    return cur_roman, cur_name


def get_next_contract(points: int):
    """Возвращает (название, надо, не_хватает) до следующего контракта. Если MAX — (None, None, 0)."""
    for need, name, _reward in sorted(CONTRACT_LEVELS):
        if points < need:
            return name, need, need - points
    return None, None, 0


def fmt_progress(points: int) -> str:
    nxt, need, miss = get_next_contract(points)
    if nxt is None:
        return "MAX 🏆"
    return f"до {nxt}: надо {need}, не хватает {fmt_points(miss)}"


def find_activity_key(db: dict, ident: str):
    s = ident.strip()
    # по discord mention <@123> / id
    digits = "".join(c for c in s if c.isdigit())
    if digits and digits in db:
        return digits
    for k, v in db.items():
        if str(v.get("discord_id")) == digits and digits:
            return k
    # по статику
    if s in db:
        return s
    for k, v in db.items():
        if str(v.get("static", "")).lower() == s.lower():
            return k
        if str(v.get("nick", "")).lower() == s.lower():
            return k
    # частичное по нику
    for k, v in db.items():
        if s.lower() in str(v.get("nick", "")).lower():
            return k
    return None


def build_activity_embed():
    db = load_activity()
    rows = []
    for k, v in db.items():
        h = entry_hours(v)
        p = entry_points(v)
        roman, _name = get_contract(p)
        rows.append((v.get("nick", "?"), h, p, roman, v))
    rows.sort(key=lambda x: x[2], reverse=True)

    active = [r for r in rows if r[1] >= ACTIVE_MIN_HOURS]
    inactive = [r for r in rows if r[1] < ACTIVE_MIN_HOURS]

    e = discord.Embed(
        title="📊 АКТИВНОСТЬ ГС",
        description="╔════════════════════════════╗\n       📊 АКТИВНОСТЬ ГС\n╚════════════════════════════╝",
        color=discord.Color.green(),
    )
    if active:
        txt = "\n".join(f"{i+1}. {n} — {fmt_hm(h)} ({int(h*60)} мин) — {fmt_points(p)} баллов — {fmt_progress(p)}" for i, (n, h, p, _r, _v) in enumerate(active[:15]))
        e.add_field(name="🟢 АКТИВНЫЕ", value=txt, inline=False)
    else:
        e.add_field(name="🟢 АКТИВНЫЕ", value="Пока никого", inline=False)
    if inactive:
        txt2 = "\n".join(f"{i+1}. {n} — {fmt_hm(h)} ({int(h*60)} мин) — {fmt_points(p)} баллов — {fmt_progress(p)}" for i, (n, h, p, _r, _v) in enumerate(inactive[:15]))
        e.add_field(name="🔴 НЕАКТИВНЫЕ", value=txt2, inline=False)
    else:
        e.add_field(name="🔴 НЕАКТИВНЫЕ", value="—", inline=False)

    e.add_field(name="━━━━━━━━━━━━━━━━━━━━━━", value="📈 **СИСТЕМА ПОВЫШЕНИЙ**", inline=False)
    medals = ["🥉", "🥈", "🥇", "🏆"]
    for i, (need, name, reward) in enumerate(sorted(CONTRACT_LEVELS)):
        med = medals[i] if i < len(medals) else "•"
        e.add_field(name=f"{med} {name}", value=f"Требование: {need} баллов\nНаграда: {reward}", inline=True)
    e.set_footer(text=f"3 часа в войсе = 1 балл • Обновлено {datetime.now(MSK).strftime('%d.%m %H:%M')}")
    return e


def build_contracts_embed():
    db = load_activity()
    rows = []
    for k, v in db.items():
        h = entry_hours(v)
        p = entry_points(v)
        roman, _name = get_contract(p)
        status = "🟢 Активен" if h >= ACTIVE_MIN_HOURS else "🔴 Неактивен"
        rows.append((v.get("nick", "?"), h, p, roman, status))
    rows.sort(key=lambda x: x[2], reverse=True)

    e = discord.Embed(title="📑・контракты", description="Игрок • Часы • Баллы • Контракт • Надо / Не хватает • Статус", color=discord.Color.blue())
    if not rows:
        e.add_field(name="Таблица", value="Пока пусто. Зайдите в войс — часы начнут капать.", inline=False)
    else:
        lines = []
        for n, h, p, roman, st in rows[:15]:
            nxt, need, miss = get_next_contract(p)
            if nxt is None:
                prog = "MAX"
            else:
                prog = f"надо {need}, не хватает {fmt_points(miss)}"
            lines.append(f"**{n}** | {fmt_hm(h)} | {fmt_points(p)} | {roman} | {prog} | {st}")
        e.add_field(name=f"Всего: {len(rows)}", value="\n".join(lines), inline=False)
    e.set_footer(text=f"Контракты: {' / '.join(f'{n}={need}' for need, n, _r in sorted(CONTRACT_LEVELS))}")
    return e


def get_anketa_target(guild: discord.Guild):
    """Куда слать анкеты: сначала явный выбор (!анкета #канал), потом поиск по имени."""
    try:
        meta = load_activity_meta()
        cid = meta.get(f"{guild.id}_anketa_channel")
        if cid:
            ch = guild.get_channel(int(cid))
            if isinstance(ch, discord.TextChannel):
                return ch
    except Exception:
        pass
    return find_channel_fuzzy(guild, ANKETA_TARGET_NAMES)


def build_anketa_example_embed(target_mention: str = "—"):
    e = discord.Embed(title="📝 Новая анкета (ПРИМЕР)", description="Так будет выглядеть запись в другом чате.", color=discord.Color.gold())
    e.add_field(name="Статик", value="`12345`", inline=True)
    e.add_field(name="Discord", value="@Nick_Name", inline=True)
    e.add_field(name="РП-ник", value="Sasha Reval", inline=True)
    e.add_field(name="Имя в реальной жизни", value="Саша", inline=True)
    e.add_field(name="Телефон", value="`79998887766`", inline=False)
    e.add_field(name="Карта", value="`2200 0000 0000 0000`", inline=False)
    e.add_field(name="Ник в Discord", value="`Sasha Reval | Саша`", inline=False)
    e.set_footer(text=f"Пойдёт в канал: {target_mention}")
    return e


def build_activity_rows(guild: discord.Guild):
    """Полный список: кто сколько был в войсе + кто вообще не заходил. Сортировка: сначала по часам."""
    db = load_activity()
    now_ts = datetime.now(MSK).timestamp()
    rows = []
    seen_ids = set()
    for m in guild.members:
        if m.bot:
            continue
        uid = str(m.id)
        seen_ids.add(uid)
        entry = db.get(uid, {})
        base_sec = int(entry.get("seconds", 0))
        # живая сессия: человек прямо сейчас в войсе — добавляем к показу
        if uid in voice_join_ts:
            try:
                base_sec += max(0, int(now_ts - voice_join_ts[uid]))
            except Exception:
                pass
        hours = round(base_sec / 3600 + float(entry.get("manual_hours", 0)), 2)
        # баллы считаем от тех же живых часов
        tmp = dict(entry)
        tmp["seconds"] = base_sec
        points = entry_points(tmp) if entry else 0
        roman, _n = get_contract(points)
        in_voice = m.voice is not None and m.voice.channel is not None
        was = hours > 0 or points > 0 or in_voice or (uid in db)
        # был ли хоть раз: если есть запись с секундами/часами/баллами — был
        ever = (base_sec >= 60) or float(entry.get("manual_hours", 0)) > 0 or int(entry.get("manual_points", 0)) != 0 or float(entry.get("contract_points", 0)) != 0 or in_voice
        rows.append({
            "display": m.display_name, "mention": m.mention, "id": uid,
            "hours": hours, "points": points, "roman": roman,
            "was": ever, "in_voice": in_voice,
        })
    # те кто вышел с сервера но есть в базе — тоже показываем в конце блока "был"
    for uid, entry in db.items():
        if uid in seen_ids:
            continue
        base_sec = int(entry.get("seconds", 0))
        hours = round(base_sec / 3600 + float(entry.get("manual_hours", 0)), 2)
        points = entry_points(entry)
        roman, _n = get_contract(points)
        rows.append({
            "display": entry.get("nick", f"id:{uid}"), "mention": entry.get("nick", f"id:{uid}"), "id": uid,
            "hours": hours, "points": points, "roman": roman,
            "was": True, "in_voice": False, "left": True,
        })
    # сортировка: был (по часам вниз) -> не заходил (по нику)
    was_rows = sorted([r for r in rows if r["was"]], key=lambda x: (-x["hours"], -x["points"], x["display"].lower()))
    never_rows = sorted([r for r in rows if not r["was"]], key=lambda x: x["display"].lower())
    return was_rows + never_rows


class ActivityPagesView(discord.ui.View):
    """Листалка активности: 10 человек на странице, стрелки ◀ ▶."""

    def __init__(self, guild: discord.Guild, per_page: int = 10):
        super().__init__(timeout=180)
        self.guild_id = guild.id
        self.per_page = per_page
        self.page = 0
        self.refresh_rows(guild)

    def refresh_rows(self, guild: discord.Guild):
        self.rows = build_activity_rows(guild)
        self.total_pages = max(1, (len(self.rows) + self.per_page - 1) // self.per_page)
        self.page = max(0, min(self.page, self.total_pages - 1))

    def make_embed(self) -> discord.Embed:
        start = self.page * self.per_page
        chunk = self.rows[start:start + self.per_page]
        was_count = sum(1 for r in self.rows if r["was"])
        never_count = len(self.rows) - was_count
        e = discord.Embed(
            title=f"📊 Активность войсов — стр. {self.page + 1}/{self.total_pages}",
            description=f"Был: **{was_count}** • Не заходил: **{never_count}** • Всего: **{len(self.rows)}**",
            color=discord.Color.green(),
        )
        if not chunk:
            e.add_field(name="Список", value="Пока пусто.", inline=False)
        else:
            lines = []
            for i, r in enumerate(chunk, start=start + 1):
                voice_mark = " 🎙️" if r.get("in_voice") else ""
                left_mark = " (вышел)" if r.get("left") else ""
                if r["was"]:
                    act = "🟢" if r["hours"] >= ACTIVE_MIN_HOURS else "🔴"
                    lines.append(
                        f"**{i}.** {act} {r['display']}{left_mark}{voice_mark} — **{fmt_hm(r['hours'])}** ({int(r['hours']*60)} мин) — **{fmt_points(r['points'])}** баллов — {r['roman']} — {fmt_progress(r['points'])}"
                    )
                else:
                    lines.append(f"**{i}.** {r['display']} — 0 мин — 🔴 не заходил")
            # режем по лимиту Discord (1024 на field)
            text = "\n".join(lines)
            if len(text) > 1000:
                text = text[:1000] + "…"
            e.add_field(name=f"👥 Люди ({start + 1}–{start + len(chunk)})", value=text, inline=False)
        e.add_field(name="━━━━━━━━━━━━━━━", value="📈 I=50 • II=100 • III=150 • IV=250", inline=False)
        e.set_footer(text=f"10 на странице • Листай стрелками • {datetime.now(MSK).strftime('%d.%m %H:%M')}")
        return e

    async def _update(self, interaction: discord.Interaction):
        guild = interaction.guild
        if guild is not None and guild.id == self.guild_id:
            self.refresh_rows(guild)
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.page > 0:
            self.page -= 1
        else:
            self.page = self.total_pages - 1
        await self._update(interaction)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.page < self.total_pages - 1:
            self.page += 1
        else:
            self.page = 0
        await self._update(interaction)


class SimplePagesView(discord.ui.View):
    """Универсальная листалка по 10 строк: для !анкеты и !контракты."""

    def __init__(self, title: str, lines: list, per_page: int = 10, footer: str = None):
        super().__init__(timeout=180)
        self.title = title
        self.lines = lines
        self.per_page = per_page
        self.page = 0
        self.footer = footer or "10 на странице • Листай стрелками ◀ ▶"
        self.total_pages = max(1, (len(lines) + per_page - 1) // per_page)

    def make_embed(self) -> discord.Embed:
        start = self.page * self.per_page
        chunk = self.lines[start:start + self.per_page]
        e = discord.Embed(title=f"{self.title} — стр. {self.page + 1}/{self.total_pages}", color=discord.Color.blue())
        text = "\n".join(chunk) if chunk else "Пока пусто."
        if len(text) > 4000:
            text = text[:4000] + "…"
        # Discord description лимит 4096 — ок, lines по 10 шт влезут
        e.description = text
        e.set_footer(text=self.footer)
        return e

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = self.total_pages - 1 if self.page <= 0 else self.page - 1
        await interaction.response.edit_message(embed=self.make_embed(), view=self)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.page = 0 if self.page >= self.total_pages - 1 else self.page + 1
        await interaction.response.edit_message(embed=self.make_embed(), view=self)


def track_voice_activity(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
    try:
        if before.channel == after.channel:
            return
        now = datetime.now(MSK).timestamp()
        uid = str(member.id)
        # вышел / перешёл — закрываем сессию
        if before.channel is not None and uid in voice_join_ts:
            delta = int(now - voice_join_ts.pop(uid, now))
            if delta < 0:
                delta = 0
            if delta > 12 * 3600:  # защита от висяков после рестарта
                delta = 0
            if delta >= 60:  # меньше минуты не считаем
                db = load_activity()
                if uid not in db:
                    db[uid] = {"nick": member.display_name, "static": "", "discord_id": member.id,
                               "seconds": 0, "manual_hours": 0.0, "manual_points": 0, "contract_points": 0, "history": []}
                db[uid]["seconds"] = int(db[uid].get("seconds", 0)) + delta
                db[uid]["nick"] = member.display_name
                save_activity(db)
        # зашёл / перешёл — открываем сессию
        if after.channel is not None:
            voice_join_ts[uid] = now
            ensure_activity_entry(uid, member.display_name)
    except Exception as ex:
        print(f"[track_voice_activity ошибка]: {ex}")


@tasks.loop(minutes=10)
async def update_activity_boards():
    try:
        # авто-доски выключены по умолчанию — шлём только вручную или если включили !автодоски вкл
        meta = load_activity_meta()
        auto_on = meta.get("auto_boards", AUTO_BOARDS_ENABLED)
        if not auto_on:
            return
        for guild in bot.guilds:
            ch_act = find_channel_fuzzy(guild, ACTIVITY_CHANNEL_NAMES)
            if ch_act:
                try:
                    msg = None
                    mid = meta.get(f"{guild.id}_activity")
                    if mid:
                        try:
                            msg = await ch_act.fetch_message(mid)
                        except Exception:
                            msg = None
                    if msg:
                        await msg.edit(embed=build_activity_embed())
                    else:
                        # ищем последнее сообщение бота
                        async for m in ch_act.history(limit=20):
                            if m.author == bot.user and m.embeds:
                                msg = m
                                break
                        if msg:
                            await msg.edit(embed=build_activity_embed())
                            meta[f"{guild.id}_activity"] = msg.id
                        else:
                            msg = await ch_act.send(embed=build_activity_embed())
                            meta[f"{guild.id}_activity"] = msg.id
                except Exception as ex:
                    print(f"[board activity err]: {ex}")
            ch_con = find_channel_fuzzy(guild, CONTRACTS_CHANNEL_NAMES)
            if ch_con:
                try:
                    msg = None
                    mid = meta.get(f"{guild.id}_contracts")
                    if mid:
                        try:
                            msg = await ch_con.fetch_message(mid)
                        except Exception:
                            msg = None
                    if msg:
                        await msg.edit(embed=build_contracts_embed())
                    else:
                        async for m in ch_con.history(limit=20):
                            if m.author == bot.user and m.embeds:
                                msg = m
                                break
                        if msg:
                            await msg.edit(embed=build_contracts_embed())
                            meta[f"{guild.id}_contracts"] = msg.id
                        else:
                            msg = await ch_con.send(embed=build_contracts_embed())
                            meta[f"{guild.id}_contracts"] = msg.id
                except Exception as ex:
                    print(f"[board contracts err]: {ex}")
        save_activity_meta(meta)
    except Exception as ex:
        print(f"[update_activity_boards]: {ex}")


@update_activity_boards.before_loop
async def before_activity_boards():
    await bot.wait_until_ready()


@bot.command(name="баллы")
async def add_points(ctx, ident: str, amount: int, *, причина: str = ""):
    """!баллы <статик/@юзер/ник> <+10 или -5> [причина] — ручное начисление."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_activity()
    key = find_activity_key(db, ident)
    # если человека ещё нет в активности — создаём по @упоминанию
    if not key:
        try:
            member = await commands.MemberConverter().convert(ctx, ident)
            key = str(member.id)
            db[key] = {"nick": member.display_name, "static": "", "discord_id": member.id,
                       "seconds": 0, "manual_hours": 0.0, "manual_points": 0, "contract_points": 0, "history": []}
        except Exception:
            return await ctx.send(f"❌ Не нашёл `{ident}`. Он должен хоть раз зайти в войс или заполнить анкету.", delete_after=10)
    db[key]["manual_points"] = int(db[key].get("manual_points", 0)) + amount
    db[key].setdefault("history", []).append(
        f"{datetime.now(MSK).strftime('%d.%m %H:%M')} — {'+' if amount>=0 else ''}{amount} от {ctx.author.mention} {f'({причина})' if причина else ''}"
    )
    save_activity(db)
    total = entry_points(db[key])
    roman, cname = get_contract(total)
    await ctx.send(
        f"✅ {db[key].get('nick')} — {'+' if amount>=0 else ''}{amount} баллов (всего **{fmt_points(total)}**, контракт **{roman}** — {fmt_progress(total)})"
    )


@bot.command(name="часы")
async def add_hours(ctx, ident: str, hours: float):
    """!часы <статик/@юзер/ник> <число> — добавить часов вручную."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_activity()
    key = find_activity_key(db, ident)
    if not key:
        return await ctx.send(f"❌ Не нашёл `{ident}`.", delete_after=10)
    db[key]["manual_hours"] = round(float(db[key].get("manual_hours", 0)) + hours, 2)
    save_activity(db)
    await ctx.send(f"✅ {db[key].get('nick')} — +{hours} ч. (всего **{entry_hours(db[key])} ч.**, баллов **{fmt_points(entry_points(db[key]))}**)")


@bot.command(name="привязать")
async def link_static(ctx, ident: str, static: str):
    """!привязать <@юзер/ник> <статик> — привязать войс-статистику к статике."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    db = load_activity()
    key = find_activity_key(db, ident)
    if not key:
        return await ctx.send(f"❌ Не нашёл `{ident}`.", delete_after=10)
    db[key]["static"] = static
    save_activity(db)
    await ctx.send(f"✅ {db[key].get('nick')} теперь привязан к статике `{static}`")


@bot.command(name="активность")
async def show_activity(ctx):
    """Кто сколько был в войсе + кто не заходил. 10 на странице, листать ◀ ▶."""
    view = ActivityPagesView(ctx.guild, per_page=10)
    await ctx.send(embed=view.make_embed(), view=view)


@bot.command(name="контракты")
async def show_contracts(ctx):
    db = load_activity()
    lines = []
    rows = []
    for k, v in db.items():
        h = entry_hours(v)
        p = entry_points(v)
        roman, _n = get_contract(p)
        rows.append((v.get("nick", "?"), h, p, roman))
    rows.sort(key=lambda x: x[2], reverse=True)
    for i, (n, h, p, roman) in enumerate(rows, start=1):
        lines.append(f"**{i}.** {n} | {fmt_hm(h)} ({int(h*60)} мин) | {fmt_points(p)} | {roman} | {fmt_progress(p)}")
    if not lines:
        lines = ["Пока пусто. Зайдите в войс — часы начнут капать."]
    view = SimplePagesView(f"📑 Контракты ({len(rows)})", lines, per_page=10)
    await ctx.send(embed=view.make_embed(), view=view)


@bot.command(name="баллы-всех", aliases=["топ", "рейтинг", "баланс"])
async def show_all_points(ctx):
    """!баллы-всех — таблица баллов + кнопки (мои / топ / как считаются)."""
    await ctx.send(embed=build_points_list_embed(), view=PointsHubView())


def collect_points_rows():
    """(ник, всего, контракты, вручную, войс) — только у кого > 0, по убыванию."""
    db = load_activity()
    rows = []
    for v in db.values():
        p = entry_points(v)
        if p <= 0:
            continue
        rows.append((
            v.get("nick") or "?",
            p,
            float(v.get("contract_points", 0) or 0),
            float(v.get("manual_points", 0) or 0),
            entry_voice_points(v),
        ))
    rows.sort(key=lambda x: x[1], reverse=True)
    return rows, len(db)


def build_points_list_embed() -> discord.Embed:
    """Публичная таблица: топ-10 с полной расшифровкой баллов."""
    rows, people = collect_points_rows()
    e = discord.Embed(title="⭐ БАЛЛЫ ВСЕХ", color=discord.Color.gold())
    if not rows:
        e.description = (
            "Пока ни у кого нет баллов.\n\n"
            "Нажми **⭐ Мои баллы** — покажу лично тебе.\n"
            "**📋 Топ всех** — полный список с расшифровкой.\n"
            "**💰 Как считаются** — откуда берутся баллы."
        )
        return e
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i, (n, p, c, m, vo) in enumerate(rows[:10], start=1):
        head = medals[i - 1] if i <= 3 else f"**{i}.**"
        lines.append(
            f"{head} {n} — **{fmt_points(p)}** б.\n"
            f"　└ контракты `{fmt_points(c)}` • войс `{vo}` • вручную `{fmt_points(m)}`"
        )
    total = round(sum(r[1] for r in rows), 2)
    e.description = "\n".join(lines)
    e.set_footer(text=f"С баллами: {len(rows)} из {people} • Сумма: {fmt_points(total)} • Полный список — кнопка «Топ всех»")
    return e


class PointsHubView(discord.ui.View):
    """Кнопки баллов: свои (только тебе), все, как считаются."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Мои баллы", emoji="⭐", style=discord.ButtonStyle.primary, custom_id="points_mine")
    async def mine(self, interaction: discord.Interaction, button: discord.ui.Button):
        e = build_stats_embed_for(interaction.user, interaction.user.display_name)
        await interaction.response.send_message(embed=e, ephemeral=True)

    @discord.ui.button(label="Топ всех", emoji="📋", style=discord.ButtonStyle.success, custom_id="points_all")
    async def all_people(self, interaction: discord.Interaction, button: discord.ui.Button):
        rows, _people = collect_points_rows()
        if not rows:
            return await interaction.response.send_message("⭐ Пока ни у кого нет баллов.", ephemeral=True)
        lines = [
            f"**{i}.** {n} — **{fmt_points(p)}** б. (контракты {fmt_points(c)} + войс {vo} + вручную {fmt_points(m)})"
            for i, (n, p, c, m, vo) in enumerate(rows, start=1)
        ]
        total = round(sum(r[1] for r in rows), 2)
        view = SimplePagesView(
            "⭐ Баллы всех",
            lines,
            per_page=10,
            footer=f"Людей с баллами: {len(rows)} • Сумма: {fmt_points(total)} • 10 на странице ◀ ▶",
        )
        await interaction.response.send_message(embed=view.make_embed(), view=view, ephemeral=True)

    @discord.ui.button(label="Как считаются", emoji="💰", style=discord.ButtonStyle.secondary, custom_id="points_rates")
    async def how(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(embed=build_rates_embed(), ephemeral=True)


@bot.command(name="обнулить-баллы", aliases=["сброс-баллов", "обнулитьбаллы"])
async def reset_all_points(ctx, confirm: str = ""):
    """!обнулить-баллы да — обнулить баллы у всех (часы в войсе сохраняются)."""
    if ctx.author.id != OWNER_ID and not ctx.author.guild_permissions.administrator:
        return await ctx.send("❌ Только для владельца/администратора.", delete_after=5)
    db = load_activity()
    if not db:
        return await ctx.send("База пуста — обнулять нечего.")
    if confirm.strip().lower() not in ("да", "yes", "+", "подтверждаю"):
        rows = sorted(
            ((v.get("nick") or "?", entry_points(v)) for v in db.values()),
            key=lambda x: x[1],
            reverse=True,
        )
        top = "\n".join(f"• {n} — {fmt_points(p)}" for n, p in rows[:5]) or "—"
        return await ctx.send(
            "⚠️ **Обнуление баллов у всех**\n"
            f"Людей в базе: **{len(db)}**\n\n"
            f"Сейчас в топе:\n{top}\n\n"
            "Часы в войсе **останутся**, но баллы (контракты + ручные + войс) начнут копиться заново.\n"
            "Подтвердить: `!обнулить-баллы да`"
        )
    stamp = datetime.now(MSK).strftime("%d.%m %H:%M")
    count = 0
    for v in db.values():
        try:
            total_sec = int(v.get("seconds", 0)) + int(float(v.get("manual_hours", 0) or 0) * 3600)
        except Exception:
            total_sec = int(v.get("seconds", 0) or 0)
        v["points_offset_sec"] = total_sec   # войс-баллы считаем с нуля отсюда
        v["contract_points"] = 0
        v["manual_points"] = 0
        hist = v.get("history") or []
        hist.append(f"{stamp} — баллы обнулены ({ctx.author.display_name})")
        v["history"] = hist[-30:]
        count += 1
    save_activity(db)
    await ctx.send(f"✅ Баллы обнулены у **{count}** чел. Часы в войсе сохранены, начисление идёт заново с 0.")


def build_stats_embed_for(target: discord.Member, requester_name: str = "—") -> discord.Embed:
    """Строит embed личной статистики (в минутах, понятно)."""
    db = load_activity()
    uid = str(target.id)
    entry = db.get(uid)
    now_ts = datetime.now(MSK).timestamp()
    if entry:
        base_sec = int(entry.get("seconds", 0))
        if uid in voice_join_ts:
            try:
                base_sec += max(0, int(now_ts - voice_join_ts[uid]))
            except Exception:
                pass
        tmp = dict(entry)
        tmp["seconds"] = base_sec
        hours = round(base_sec / 3600 + float(entry.get("manual_hours", 0)), 2)
        voice_pts = entry_voice_points(tmp)
        manual_pts = float(entry.get("manual_points", 0))
        contract_pts = float(entry.get("contract_points", 0))
        total = round(voice_pts + manual_pts + contract_pts, 2)
        static = entry.get("static") or "—"
        hist = entry.get("history", [])[-5:]
    else:
        hours, voice_pts, manual_pts, contract_pts, total, static, hist = 0, 0, 0, 0, 0, "—", []
        base_sec = 0
    roman, cname = get_contract(total)
    ranked = sorted((entry_points(v) for v in db.values()), reverse=True)
    place = next((i + 1 for i, p in enumerate(ranked) if total >= p), len(ranked) + 1) if ranked else 1
    try:
        in_voice = target.voice is not None and target.voice.channel is not None
    except Exception:
        in_voice = False
    total_min = int(base_sec // 60)
    e = discord.Embed(title=f"📊 Статистика: {target.display_name}", color=discord.Color.green())
    e.add_field(
        name="⏱ Время в войсе",
        value=f"**{fmt_hm(seconds=base_sec)}** ({total_min} мин / {hours} ч.){' 🎙️ сейчас в войсе' if in_voice else ''}\n{voice_progress_text(base_sec)}",
        inline=False,
    )
    e.add_field(name="⭐ Баллы", value=f"Всего **{fmt_points(total)}** (войс {fmt_points(voice_pts)} + контракты {fmt_points(contract_pts)} + вручную {fmt_points(manual_pts)})", inline=False)
    e.add_field(name="📜 Контракт", value=f"**{roman}** ({cname})", inline=True)
    e.add_field(name="🎯 Дальше", value=fmt_progress(total), inline=True)
    e.add_field(name="🏆 Место в топе", value=f"**{place}** из {max(len(ranked), 1)}", inline=True)
    e.add_field(name="🔑 Статик", value=f"`{static}`", inline=True)
    e.add_field(name="🕘 История", value="\n".join(hist) or "Пока пусто", inline=False)
    e.set_footer(text=f"Запросил {requester_name} • {datetime.now(MSK).strftime('%d.%m %H:%M')}")
    return e


class MyStatsView(discord.ui.View):
    """Кнопка 'Моя статистика' — ответ виден ТОЛЬКО нажавшему (ephemeral)."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="📊 Моя статистика", style=discord.ButtonStyle.primary, custom_id="mystats_show")
    async def show_mine(self, interaction: discord.Interaction, button: discord.ui.Button):
        e = build_stats_embed_for(interaction.user, interaction.user.display_name)
        await interaction.response.send_message(embed=e, ephemeral=True)


@bot.command(name="стата")
async def my_stats(ctx, member: discord.Member = None):
    """!стата — кнопка, нажми и увидишь СВОЮ стату (невидимая, только тебе). !стата @юзер — показать юзера."""
    if member is not None:
        await ctx.send(embed=build_stats_embed_for(member, ctx.author.display_name))
        return
    e = discord.Embed(
        title="📊 Твоя статистика",
        description="Нажми кнопку ниже — бот покажет **твою** статистику.\nЕё увидишь **только ты** (невидимое сообщение).",
        color=discord.Color.blue(),
    )
    await ctx.send(embed=e, view=MyStatsView())


@bot.command(name="обновить-доски")
async def refresh_boards(ctx):
    """Создать/обновить сообщения в каналах активности и контрактов."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    meta = load_activity_meta()
    ch_act = find_channel_fuzzy(ctx.guild, ACTIVITY_CHANNEL_NAMES)
    ch_con = find_channel_fuzzy(ctx.guild, CONTRACTS_CHANNEL_NAMES)
    if not ch_act and not ch_con:
        return await ctx.send(
            f"❌ Не нашёл каналы. Создай каналы со словами {ACTIVITY_CHANNEL_NAMES} и {CONTRACTS_CHANNEL_NAMES} "
            f"или поменяй списки в bot.py (ACTIVITY_CHANNEL_NAMES / CONTRACTS_CHANNEL_NAMES).",
            delete_after=15,
        )
    if ch_act:
        msg = await ch_act.send(embed=build_activity_embed())
        meta[f"{ctx.guild.id}_activity"] = msg.id
    if ch_con:
        msg2 = await ch_con.send(embed=build_contracts_embed())
        meta[f"{ctx.guild.id}_contracts"] = msg2.id
    save_activity_meta(meta)
    await ctx.send(f"✅ Доски обновлены: {ch_act.mention if ch_act else '—'} {ch_con.mention if ch_con else '—'}")


@bot.command(name="автодоски")
async def auto_boards(ctx, режим: str = ""):
    """!автодоски вкл / выкл — авто-рассылка досок в каналы (по умолчанию ВЫКЛ)."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    meta = load_activity_meta()
    r = режим.lower().strip()
    if r in ("вкл", "on", "1", "да"):
        meta["auto_boards"] = True
        save_activity_meta(meta)
        return await ctx.send("✅ Авто-доски ВКЛ — бот будет сам обновлять каналы каждые 10 мин.")
    if r in ("выкл", "off", "0", "нет"):
        meta["auto_boards"] = False
        save_activity_meta(meta)
        return await ctx.send("✅ Авто-доски ВЫКЛ — бот больше сам ничего слать не будет. Только по `!активность` / `!контракты` / `!обновить-доски`.")
    cur = meta.get("auto_boards", AUTO_BOARDS_ENABLED)
    await ctx.send(f"ℹ️ Сейчас: **{'ВКЛ' if cur else 'ВЫКЛ'}**. Включить: `!автодоски вкл`, выключить: `!автодоски выкл`")


@bot.command(name="убрать-доски")
async def clear_boards(ctx):
    """Удалить сообщения досок бота из каналов активности/контрактов."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    meta = load_activity_meta()
    removed = 0
    for key in (f"{ctx.guild.id}_activity", f"{ctx.guild.id}_contracts"):
        mid = meta.pop(key, None)
        if mid:
            for ch in ctx.guild.text_channels:
                try:
                    msg = await ch.fetch_message(mid)
                    if msg and msg.author == bot.user:
                        await msg.delete()
                        removed += 1
                        break
                except Exception:
                    continue
    # подчищаем последние сообщения бота в этих каналах
    for names in (ACTIVITY_CHANNEL_NAMES, CONTRACTS_CHANNEL_NAMES):
        ch = find_channel_fuzzy(ctx.guild, names)
        if ch:
            try:
                async for m in ch.history(limit=10):
                    if m.author == bot.user and m.embeds:
                        try:
                            await m.delete()
                            removed += 1
                        except Exception:
                            pass
                        break
            except Exception:
                pass
    save_activity_meta(meta)
    # и сразу выключаем авто-рассылку чтобы не прислал заново
    meta = load_activity_meta()
    meta["auto_boards"] = False
    save_activity_meta(meta)
    await ctx.send(f"✅ Убрал сообщений: {removed}. Авто-доски теперь ВЫКЛ.")


@bot.command(name="сброс-сезона")
async def reset_season(ctx):
    """Обнулить часы и баллы всем (начать сезон заново)."""
    if ctx.author.id != OWNER_ID and not ctx.author.guild_permissions.administrator:
        return await ctx.send("❌ Только для владельца/администратора.", delete_after=5)
    save_activity({})
    voice_join_ts.clear()
    # сразу перерегистрируем тех кто сейчас в войсе
    for vc in ctx.guild.voice_channels:
        for m in vc.members:
            if not m.bot:
                ensure_activity_entry(str(m.id), m.display_name)
                voice_join_ts[str(m.id)] = datetime.now(MSK).timestamp()
    await ctx.send("✅ Сезон сброшен: часы и баллы обнулены.")


def build_rates_embed() -> discord.Embed:
    """Понятная таблица: сколько чего сдать на 1 балл."""
    rates = load_contract_rates()
    e = discord.Embed(
        title="💰 Как считаются баллы",
        description=(
            "Баллы **дробные**: сдал меньше нормы — получишь пропорционально.\n"
            "Начисляются автоматом при **✅ Принять** отчёт.\n"
            f"Баллы за войс: **1 балл за каждые {int(VOICE_SECONDS_PER_POINT // 3600)} ч**."
        ),
        color=discord.Color.gold(),
    )
    e.add_field(name="🐟 Дары Моря", value=f"**{points_threshold_text(rates.get('Дары Моря'))}**\nнапр. 50 шт = {fmt_points(50 * float(rates.get('Дары Моря', 0)))} б.", inline=True)
    e.add_field(name="👕 Ателье 4", value=f"**{points_threshold_text(rates.get('Ателье 4'))}**\nнапр. 30 = {fmt_points(30 * float(rates.get('Ателье 4', 0)))} б.", inline=True)
    e.add_field(name="📦 Корабль", value=f"**{points_threshold_text(rates.get('Корабль'))}**\nнапр. 60 = {fmt_points(60 * float(rates.get('Корабль', 0)))} б.", inline=True)
    e.add_field(name="⛏️ Металлургия 4", value=f"`{rates.get('Металлургия 4')}` за 1 руду\n750 = {fmt_points(750 * float(rates.get('Металлургия 4', 0)))} б.", inline=True)
    e.add_field(name="⚡ Активация", value=f"база `{rates.get('Активация контракта')}`\nДары Моря 1–8: `2 000–8 000`\nМеталлургия 4: `{rates.get('Активация:⚡ Металлургия 4')}`\nКорабль: `{rates.get('Активация:⚡ Корабль')}`\nАтелье 4: `{rates.get('Активация:⚡ Ателье 4')}`", inline=False)
    e.add_field(
        name="📜 Контракты (порог баллов)",
        value=" / ".join(f"{n}={need}" for need, n, _r in sorted(CONTRACT_LEVELS)),
        inline=False,
    )
    e.set_footer(text='Менять: !ставка "Дары Моря" 0.04  |  !ставка "Ателье 4" 0.0667  |  !ставка Корабль 0.0333')
    return e


@bot.command(name="прайс", aliases=["прайс-лист"])
async def show_price_list(ctx):
    """Актуальный прайс-лист: цены, награды и активация контрактов."""
    await ctx.send(embeds=build_price_embeds())


@bot.command(name="ставки")
async def show_rates(ctx):
    """Показать сколько баллов даётся за контракты."""
    await ctx.send(embed=build_rates_embed())


@bot.command(name="ставка")
async def set_rate(ctx, категория: str, значение: float):
    """!ставка <категория> <число> — поменять курс. Пример: !ставка "Металлургия 4" 0.08"""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    rates = load_contract_rates()
    # ищем ключ без учёта регистра
    found = None
    for k in list(rates.keys()) + list(ALL_DATA.keys()):
        if k.lower() == категория.lower():
            found = k
            break
    key = found or категория
    rates[key] = float(значение)
    save_contract_rates(rates)
    await ctx.send(f"✅ Ставка `{key}` теперь `{значение}`. Проверь `!ставки`")


# ============================================================
# --- ПОЛУЧЕНИЕ РОЛЕЙ: анкета + правила + ник ---
# ============================================================

ROLE_GETTING_CHANNEL_NAMES = ["получение-ролей", "роли", "получение-ролей", "выдача-ролей", "роль"]
RULES_CHANNEL_NAMES = ["правила", "rules", "правила-сервера", "правила-сервера"]
ROLE_TO_GIVE_NAMES = ["Участник", "Участник сервера", "Игрок", "Участник семьи"]

RULES_READ_DB_PATH = DATA_DIR / "rules_read.json"


def load_rules_read():
    try:
        if RULES_READ_DB_PATH.exists():
            return json.loads(RULES_READ_DB_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"[Ошибка чтения rules_read.json]: {e}")
    return {}


def save_rules_read(data):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        RULES_READ_DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[Ошибка записи rules_read.json]: {e}")


def has_filled_anketa(guild, user_id):
    """Проверяет, заполнил ли пользователь анкету в базе (по discord_id)."""
    db = load_ankety()
    for static, a in db.items():
        if a.get("discord_id") == user_id:
            return True
    return False


def has_approved_anketa(guild, user_id):
    """Проверяет, что анкета пользователя заполнена И одобрена админом (статус ✅)."""
    db = load_ankety()
    for static, a in db.items():
        if a.get("discord_id") == user_id and str(a.get("status", "")).startswith("✅"):
            return True
    return False


def has_read_rules(user_id):
    """Проверяет, прочитал ли пользователь правила."""
    data = load_rules_read()
    return str(user_id) in data


def mark_rules_read(user_id):
    """Отмечает, что пользователь прочитал правила."""
    data = load_rules_read()
    data[str(user_id)] = {
        "read_at": datetime.now(MSK).strftime("%d.%m.%Y %H:%M"),
    }
    save_rules_read(data)


def find_role_getting_channel(guild):
    return find_channel_fuzzy(guild, ROLE_GETTING_CHANNEL_NAMES)


def find_rules_channel(guild):
    return find_channel_fuzzy(guild, RULES_CHANNEL_NAMES)


def find_role_to_give(guild):
    for name in ROLE_TO_GIVE_NAMES:
        role = discord.utils.get(guild.roles, name=name)
        if role:
            return role
    return None


class RulesEmbedView(discord.ui.View):
    """Показ правил с кнопкой 'Я прочитал' (галочка №2)."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="✅ Я прочитал правила",
        style=discord.ButtonStyle.success,
        custom_id="rules_read_confirm",
    )
    async def confirm_read(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = interaction.user.id
        mark_rules_read(user_id)
        await interaction.response.send_message(
            "✅ Ты подтвердил, что прочитал правила! Теперь можешь получить роль.",
            ephemeral=True,
        )


class NicknameModal(discord.ui.Modal):
    """Модалка для установки ника: РПник | РеальноеИмя"""

    def __init__(self):
        super().__init__(title="Установи свой ник")
        self.rp_name = discord.ui.TextInput(
            label="Твой РП-ник (например: Sasha Reval)",
            placeholder="Например: Sasha Reval",
            max_length=50,
            required=True,
        )
        self.real_name = discord.ui.TextInput(
            label="Как тебя зовут в реальной жизни",
            placeholder="Например: Саша",
            max_length=50,
            required=True,
        )
        self.add_item(self.rp_name)
        self.add_item(self.real_name)

    async def on_submit(self, interaction: discord.Interaction):
        # СРАЗУ подтверждаем interaction, чтобы не было таймаута
        await interaction.response.defer(ephemeral=True, thinking=True)
        rp = self.rp_name.value.strip()
        real = self.real_name.value.strip()
        new_nick = f"{rp} | {real}"

        try:
            await interaction.user.edit(nick=new_nick)
        except discord.Forbidden:
            return await interaction.followup.send(
                "❌ У бота нет прав менять ники! Дай право «Изменение ников участников».",
                ephemeral=True,
            )

        # Даём роль
        role = find_role_to_give(interaction.guild)
        if role:
            try:
                await interaction.user.add_roles(role)
                role_text = f"\n✅ Роль **{role.name}** выдана!"
            except discord.Forbidden:
                role_text = "\n⚠️ Не удалось выдать роль (проверь права бота и позицию роли в списке)."
        else:
            role_text = "\n⚠️ Роль не найдена. Настрой ROLE_TO_GIVE_NAMES в bot.py."

        await interaction.followup.send(
            f"✅ Твой ник установлен: **{new_nick}**{role_text}",
            ephemeral=True,
        )


class RoleGettingPanelView(discord.ui.View):
    """Панель получения ролей в канале #получение-ролей."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="📝 Заполнить базу",
        style=discord.ButtonStyle.primary,
        custom_id="role_fill_db",
    )
    async def fill_db(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(AnketaModal())

    @discord.ui.button(
        label="📜 Прочитать правила",
        style=discord.ButtonStyle.secondary,
        custom_id="role_read_rules",
    )
    async def read_rules(self, interaction: discord.Interaction, button: discord.ui.Button):
        rules_text = (
            "**ПРАВИЛА СЕРВЕРА**\n\n"
            "1. Будь вежлив с другими участниками.\n"
            "2. Не спамь и не флуди в каналах.\n"
            "3. Не используй ненормативную лексику в общих каналах.\n"
            "4. Не рекламируй другие серверы без разрешения админа.\n"
            "5. Следуй инструкциям модераторов и администрации.\n"
            "6. Не создавай несколько аккаунтов.\n"
            "7. Уважай чужое мнение и личное пространство.\n\n"
            "Прочитай все пункты до конца и нажми кнопку ниже."
        )
        embed = discord.Embed(
            title="📜 Правила сервера",
            description=rules_text,
            color=discord.Color.blue(),
        )
        embed.set_footer(text="После прочтения нажми «Я прочитал правила»")
        await interaction.response.send_message(
            embed=embed,
            view=RulesEmbedView(),
            ephemeral=True,
        )

    @discord.ui.button(
        label="🎭 Получить роль",
        style=discord.ButtonStyle.success,
        custom_id="role_get_role",
    )
    async def get_role(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = interaction.user.id

        # Проверка 1: анкета заполнена и одобрена админом
        if not has_approved_anketa(interaction.guild, user_id):
            if has_filled_anketa(interaction.guild, user_id):
                return await interaction.response.send_message(
                    "⏳ Твоя анкета ещё на проверке у администрации. Дождись одобрения — тебе придёт уведомление в ЛС.",
                    ephemeral=True,
                )
            return await interaction.response.send_message(
                "❌ Сначала заполни базу данных (анкету) и дождись одобрения админом! Нажми кнопку «📝 Заполнить базу».",
                ephemeral=True,
            )

        # Проверка 2: прочитаны ли правила
        if not has_read_rules(user_id):
            return await interaction.response.send_message(
                "❌ Сначала прочти правила! Нажми кнопку «📜 Прочитать правила».",
                ephemeral=True,
            )

        # Обе галочки есть — выдаём роль (ник уже установлен при заполнении анкеты)
        await interaction.response.defer(ephemeral=True, thinking=True)
        role = find_role_to_give(interaction.guild)
        if role:
            try:
                if role not in interaction.user.roles:
                    await interaction.user.add_roles(role)
                text = f"✅ Роль **{role.name}** выдана!"
            except discord.Forbidden:
                text = "⚠️ Не удалось выдать роль — проверь права бота и позицию роли."
        else:
            text = "⚠️ Роль для выдачи не найдена (ROLE_TO_GIVE_NAMES в bot.py)."
        await interaction.followup.send(
            f"✅ Анкета одобрена, правила прочитаны.\n{text}\n"
            f"👤 Твой ник: **{interaction.user.display_name}**",
            ephemeral=True,
        )


@bot.command(name="роли-панель", aliases=["ролипанель", "панель-ролей", "rolepanel", "roles-panel"])
async def role_panel(ctx, channel: discord.TextChannel = None):
    """Поставить панель получения ролей. Пример: !роли-панель #получение-ролей"""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)

    target = channel or find_role_getting_channel(ctx.guild) or ctx.channel
    if not target:
        return await ctx.send(
            f"❌ Канал для получения ролей не найден! Создай канал со словом из {ROLE_GETTING_CHANNEL_NAMES} "
            f"или укажи: `!роли-панель #канал`",
            delete_after=10,
        )

    embed = discord.Embed(
        title="🎭 Получение ролей",
        description=(
            "Чтобы получить роль на сервере, пройди шаги:\n\n"
            "1️⃣ **Заполнить базу** — внести свои данные в анкету.\n"
            "   Бот сразу сменит твой ник на `РПник | Имя в реальной жизни`.\n"
            "   Анкета уйдёт в отдельный канал на проверку администрации.\n"
            "   Админ нажмёт «✅ Выдать роль» или «❌ Отклонить».\n"
            "2️⃣ **Прочитать правила** — ознакомиться с правилами сервера.\n"
            "3️⃣ **Получить роль** — когда анкета одобрена и правила прочитаны,\n"
            "   роль выдастся автоматически.\n\n"
            "Формат ника: `РПник | Имя в реальной жизни`\n"
            "Пример: `Sasha Reval | Саша`"
        ),
        color=discord.Color.purple(),
    )
    await target.send(embed=embed, view=RoleGettingPanelView())
    await ctx.send(f"✅ Панель получения ролей установлена в {target.mention}", delete_after=10)


@bot.command(name="роли-статус", aliases=["ролистатус", "проверка-ролей", "rolecheck"])
async def role_status(ctx):
    """Показывает, настроена ли система ролей. Если эта команда ответила — новая версия кода загружена."""
    if not is_officer(ctx):
        return await ctx.send("❌ Только для Админ/Модератор.", delete_after=5)
    meta = load_activity_meta()
    cid = meta.get(f"{ctx.guild.id}_anketa_channel")
    ch = ctx.guild.get_channel(int(cid)) if cid else None
    role = find_role_to_give(ctx.guild)
    e = discord.Embed(title="🎭 Статус системы ролей", color=discord.Color.purple())
    e.add_field(
        name="Канал проверки анкет",
        value=ch.mention if ch else "❌ не задан — вызови `!роли-канал #канал`",
        inline=False,
    )
    e.add_field(
        name="Роль для выдачи",
        value=f"✅ {role.mention}" if role else f"❌ не найдена (ищу: {', '.join(ROLE_TO_GIVE_NAMES)})",
        inline=False,
    )
    e.add_field(
        name="Код",
        value="✅ новая версия загружена (ты видишь эту команду — значит всё обновилось)",
        inline=False,
    )
    e.add_field(
        name="Версия анкеты",
        value="v3 — «Имя и Фамилия (РП-ник)» + «Имя в реальной жизни», ник `РПник | Имя`",
        inline=False,
    )
    await ctx.send(embed=e)


# --- Keep-alive для бесплатного Render (Web Service) ---
# Render Free умеет держать только Web Service (Worker - платный).
# Render требует, чтобы сервис слушал порт $PORT, иначе он не запустится.
# Поэтому поднимаем tiny HTTP-сервер в фоне, а бот работает как обычно.
class KeepAliveHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Bot is alive".encode("utf-8"))

    def log_message(self, format, *args):
        # чтобы не спамить в логи при каждом пинге UptimeRobot
        return


class KeepAliveHTTPServer(HTTPServer):
    # чтобы после рестарта порт освобождался сразу, а не падал с "address already in use"
    allow_reuse_address = True


def start_keep_alive():
    port = int(os.getenv("PORT", "10000"))
    server = KeepAliveHTTPServer(("0.0.0.0", port), KeepAliveHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Keep-alive server запущен на порту {port}")


def log_crash(exc_type, exc, tb):
    """Пишем падение в crash.log рядом с данными — чтобы было видно причину."""
    try:
        import traceback
        with open(DATA_DIR / "crash.log", "a", encoding="utf-8") as f:
            f.write(f"\n=== {datetime.now(MSK).strftime('%d.%m.%Y %H:%M:%S')} ===\n")
            traceback.print_exception(exc_type, exc, tb, file=f)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc, tb)


if __name__ == "__main__":
    sys.excepthook = log_crash

    # Bothost даёт токен в DISCORD_BOT_TOKEN (или BOT_TOKEN), Render - в DISCORD_TOKEN.
    # Поддерживаем все варианты, чтобы работало везде.
    TOKEN = (
        os.getenv("DISCORD_BOT_TOKEN")
        or os.getenv("DISCORD_TOKEN")
        or os.getenv("BOT_TOKEN")
    )
    if not TOKEN:
        raise ValueError(
            "Нет токена! Добавь DISCORD_TOKEN в Render -> Environment Variables, "
            "а на Bothost укажи токен в поле Bot Token (он придёт как DISCORD_BOT_TOKEN). "
            "Локально можно создать .env или выполнить set DISCORD_TOKEN=xxx"
        )

    # Keep-alive нужен только Render (Web Service). На Bothost порт не требуется,
    # и если он занят — бот раньше падал ДО подключения к Discord.
    if os.getenv("RENDER") or os.getenv("PORT"):
        try:
            start_keep_alive()
        except Exception as e:
            print(f"[keep-alive] не запустился (не критично): {type(e).__name__}: {e}")

    try:
        bot.run(TOKEN)
    except discord.LoginFailure:
        print("❌ Неверный токен бота. Проверь DISCORD_TOKEN / Bot Token в настройках хостинга.")
    except discord.PrivilegedIntentsRequired:
        print(
            "❌ В Discord Developer Portal не включены привилегированные интенты.\n"
            "   Включи: MESSAGE CONTENT INTENT, SERVER MEMBERS INTENT, PRESENCE INTENT."
        )
    except KeyboardInterrupt:
        print("Бот остановлен вручную.")
    except Exception as e:
        log_crash(type(e), e, e.__traceback__)
        print(f"❌ Бот упал: {type(e).__name__}: {e}")
        raise