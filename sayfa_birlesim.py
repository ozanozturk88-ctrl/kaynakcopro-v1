-- 1) Kaynak numarası her alt grupta 1'den başlasın
alter table birlesim drop constraint if exists birlesim_kaynak_no_benzersiz;

-- önce geçici numara ver (çakışma olmasın), sonra her grupta 1'den numarala
update birlesim set kaynak_no = 'T' || id where alt_komponent_id is not null;

update birlesim b
set kaynak_no = 'W' || s.sira, grup_ici_no = s.sira
from (
  select id, row_number() over (partition by alt_komponent_id order by id) as sira
  from birlesim
  where alt_komponent_id is not null
) s
where b.id = s.id;

-- yeni benzersizlik kuralları: grup içinde; grupsuz eski kayıtlar için proje içinde
create unique index birlesim_kaynak_no_grup_benzersiz
  on birlesim (alt_komponent_id, kaynak_no) where alt_komponent_id is not null;
create unique index birlesim_kaynak_no_grupsuz_benzersiz
  on birlesim (proje_id, kaynak_no) where alt_komponent_id is null;

-- yeni kaynağa otomatik numara: grup içinde (grupsuzda proje içinde)
create or replace function kaynak_no_ata() returns trigger
language plpgsql as $$
begin
  if new.kaynak_no is null or btrim(new.kaynak_no) = '' then
    if new.alt_komponent_id is not null then
      select 'W' || (coalesce(max(substring(kaynak_no from 2)::int), 0) + 1)
        into new.kaynak_no
        from birlesim
       where alt_komponent_id = new.alt_komponent_id and kaynak_no ~ '^W[0-9]+$';
    else
      select 'W' || (coalesce(max(substring(kaynak_no from 2)::int), 0) + 1)
        into new.kaynak_no
        from birlesim
       where proje_id = new.proje_id and alt_komponent_id is null and kaynak_no ~ '^W[0-9]+$';
    end if;
  end if;
  return new;
end $$;

-- 2) Seçenek listeleri (kaynak yöntemi, malzeme cinsi, robot ve makine markaları)
create table secenek (
  id bigint generated always as identity primary key,
  kategori text not null
    check (kategori in ('kaynak_yontemi', 'malzeme_cinsi', 'robot_markasi', 'makine_markasi')),
  deger text not null,
  sira int not null default 0,
  unique (kategori, deger)
);

insert into secenek (kategori, deger, sira)
select 'kaynak_yontemi', d, o from unnest(array[
  '111 Örtülü elektrotla ark kaynağı (MMA)',
  '121 Tozaltı ark kaynağı – tek tel',
  '131 MIG – Metal inert gaz',
  '135 MAG – Masif tel ile aktif gazaltı kaynağı',
  '141 TIG – Tungsten inert gaz kaynağı'
]) with ordinality as t(d, o);

insert into secenek (kategori, deger, sira)
select 'malzeme_cinsi', d, o from unnest(array[
  'S235JR Yapı çeliği', 'S275JR Yapı çeliği', 'S355JR Yüksek mukavemetli yapı çeliği',
  'S355MC Termomekanik haddelenmiş sac', 'S420MC Yüksek mukavemetli ince sac',
  'S460MC Yüksek mukavemetli ince sac', 'S500MC Çok yüksek mukavemetli ince sac',
  'HC260LA HSLA soğuk haddelenmiş sac', 'HC300LA HSLA soğuk haddelenmiş sac',
  'HC340LA HSLA soğuk haddelenmiş sac', 'HC380LA HSLA soğuk haddelenmiş sac',
  'HC420LA HSLA soğuk haddelenmiş sac', 'C15 Düşük karbonlu çelik', 'C22 Karbon çeliği',
  'C35 Orta karbonlu çelik', 'C45 Orta karbonlu çelik', '16MnCr5 Sementasyon çeliği',
  '20MnCr5 Sementasyon çeliği', '42CrMo4 Islah çeliği', '34CrNiMo6 Islah çeliği',
  '41Cr4 Krom alaşımlı çelik', 'DD11 Sıcak haddelenmiş', 'DD12 Sıcak haddelenmiş',
  'DD13 Sıcak haddelenmiş', 'DD14 Sıcak haddelenmiş'
]) with ordinality as t(d, o);

insert into secenek (kategori, deger, sira)
select 'robot_markasi', d, o from unnest(array[
  'ABB', 'FANUC', 'KUKA', 'Yaskawa Motoman', 'OTC Daihen', 'Panasonic', 'Kawasaki Robotics',
  'Comau', 'NACHI', 'CLOOS', 'Hyundai Robotics', 'Hyundai WIA', 'Mitsubishi Electric',
  'Staubli', 'Estun', 'EFFORT'
]) with ordinality as t(d, o);

insert into secenek (kategori, deger, sira)
select 'makine_markasi', d, o from unnest(array[
  'Fronius', 'Lincoln Electric', 'ESAB', 'Kemppi', 'EWM', 'Miller', 'SKS', 'Lorch',
  'Migatronic', 'Böhler Welding', 'GEKA', 'Magmaweld'
]) with ordinality as t(d, o);

alter table secenek enable row level security;
create policy "oku_aktif_kullanici" on secenek for select to authenticated
  using (mevcut_rol() is not null);
create policy "ekle_muhendis_vekil" on secenek for insert to authenticated
  with check (mevcut_rol() in ('muhendis', 'vekil'));
create policy "degistir_muhendis_vekil" on secenek for update to authenticated
  using (mevcut_rol() in ('muhendis', 'vekil'))
  with check (mevcut_rol() in ('muhendis', 'vekil'));
create policy "sil_muhendis_vekil" on secenek for delete to authenticated
  using (mevcut_rol() in ('muhendis', 'vekil'));
