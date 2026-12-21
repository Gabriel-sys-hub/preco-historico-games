// Abas + busca + ordenação + paginação + hover que expande o card com
// prévia em vídeo (saiu o mouse, volta a capa) + fallback de imagem.
(function () {
  "use strict";
  var POR_PAGINA = 24;
  var grade = document.getElementById("grade");
  var busca = document.getElementById("busca");
  var ordenar = document.getElementById("ordenar");
  var vazio = document.getElementById("vazio");
  var paginacao = document.getElementById("paginacao");
  var secaoOfertas = document.getElementById("ofertas");
  var secaoCupons = document.getElementById("cupons");
  var secaoFisicos = document.getElementById("fisicos");
  var secaoPerifericos = document.getElementById("perifericos");
  var abaAtual = "destaques";
  var paginaAtual = 1;
  var cards = grade
    ? Array.prototype.slice.call(grade.querySelectorAll(".card"))
    : [];

  function filtrados() {
    var termo = busca ? busca.value.trim().toLowerCase() : "";
    var temAbas = !!document.querySelector(".abas");
    return cards.filter(function (card) {
      var okAba = !temAbas
        ? true
        : abaAtual === "destaques"
          ? card.dataset.historico === "1" ||
            parseInt(card.dataset.desconto, 10) >= 75
          : card.dataset.plataforma === abaAtual;
      var okBusca = !termo || card.dataset.titulo.indexOf(termo) !== -1;
      return okAba && okBusca;
    });
  }

  function aplicar() {
    if (!grade) return;
    var lista = filtrados();
    var totalPaginas = Math.max(1, Math.ceil(lista.length / POR_PAGINA));
    if (paginaAtual > totalPaginas) paginaAtual = totalPaginas;
    var inicio = (paginaAtual - 1) * POR_PAGINA;
    var daPagina = lista.slice(inicio, inicio + POR_PAGINA);
    cards.forEach(function (card) {
      card.style.display = daPagina.indexOf(card) !== -1 ? "" : "none";
    });
    if (vazio) vazio.hidden = lista.length !== 0;
    desenharPaginacao(totalPaginas);
  }

  function desenharPaginacao(totalPaginas) {
    if (!paginacao) return;
    paginacao.innerHTML = "";
    paginacao.hidden = totalPaginas <= 1;
    if (totalPaginas <= 1) return;
    function botao(rotulo, pagina, opcoes) {
      opcoes = opcoes || {};
      var b = document.createElement("button");
      b.type = "button";
      b.className = "pagina-botao" + (opcoes.atual ? " atual" : "");
      b.textContent = rotulo;
      b.disabled = !!opcoes.desabilitado;
      if (opcoes.atual) b.setAttribute("aria-current", "page");
      if (opcoes.rotulo) b.setAttribute("aria-label", opcoes.rotulo);
      b.addEventListener("click", function () {
        paginaAtual = pagina;
        aplicar();
        if (secaoOfertas) secaoOfertas.scrollIntoView({ behavior: "smooth" });
      });
      paginacao.appendChild(b);
    }
    botao("← Anterior", paginaAtual - 1, {
      desabilitado: paginaAtual === 1,
      rotulo: "Página anterior",
    });
    for (var i = 1; i <= totalPaginas; i += 1) {
      botao(String(i), i, { atual: i === paginaAtual, rotulo: "Página " + i });
    }
    botao("Próxima →", paginaAtual + 1, {
      desabilitado: paginaAtual === totalPaginas,
      rotulo: "Próxima página",
    });
  }

  function reordenar() {
    if (!grade) return;
    var criterio = ordenar.value;
    cards.sort(function (a, b) {
      if (criterio === "preco") {
        return parseFloat(a.dataset.preco) - parseFloat(b.dataset.preco);
      }
      return (
        parseInt(b.dataset.desconto, 10) - parseInt(a.dataset.desconto, 10) ||
        parseFloat(a.dataset.preco) - parseFloat(b.dataset.preco)
      );
    });
    cards.forEach(function (card) {
      grade.appendChild(card);
    });
    paginaAtual = 1;
    aplicar();
  }

  document.querySelectorAll(".aba").forEach(function (botao) {
    botao.addEventListener("click", function () {
      document.querySelectorAll(".aba").forEach(function (b) {
        b.classList.remove("ativa");
        b.setAttribute("aria-selected", "false");
      });
      botao.classList.add("ativa");
      botao.setAttribute("aria-selected", "true");
      abaAtual = botao.dataset.aba;
      paginaAtual = 1;
      var ehEspecial =
        abaAtual === "cupons" || abaAtual === "fisicos" || abaAtual === "perifericos";
      if (secaoCupons) secaoCupons.hidden = abaAtual !== "cupons";
      if (secaoFisicos) secaoFisicos.hidden = abaAtual !== "fisicos";
      if (secaoPerifericos) secaoPerifericos.hidden = abaAtual !== "perifericos";
      if (grade) grade.style.display = ehEspecial ? "none" : "";
      if (paginacao && ehEspecial) paginacao.hidden = true;
      if (vazio && ehEspecial) vazio.hidden = true;
      if (!ehEspecial) aplicar();
    });
  });
  if (busca)
    busca.addEventListener("input", function () {
      paginaAtual = 1;
      aplicar();
    });
  if (ordenar) ordenar.addEventListener("change", reordenar);
  aplicar();

  // Imagem que falhar: tenta a reserva; se falhar também, arte CSS.
  document.querySelectorAll("img[data-iniciais]").forEach(function (img) {
    img.addEventListener("error", function aoErrar() {
      var reserva = img.dataset.reserva;
      if (reserva && img.src !== reserva) {
        img.src = reserva;
        return;
      }
      img.removeEventListener("error", aoErrar);
      var arte = document.createElement("span");
      arte.className = "arte-fallback";
      arte.setAttribute("aria-hidden", "true");
      arte.textContent = img.dataset.iniciais;
      if (img.parentNode) img.parentNode.replaceChild(arte, img);
    });
  });

  // Prévia em vídeo + box que abre no hover: passar o mouse expande o
  // card e toca o trailer maior; tirar o mouse para o vídeo, some com
  // ele e volta a capa e o tamanho padrão. Toque/foco alternam.
  var reduzMovimento = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;
  document.querySelectorAll(".midia[data-video]").forEach(function (midia) {
    var card = midia.closest ? midia.closest(".card") : null;
    var alvo = card || midia;
    var video = null;
    var timer = null;
    function tocar() {
      if (reduzMovimento) return;
      if (!video) {
        video = document.createElement("video");
        video.muted = true;
        video.loop = true;
        video.playsInline = true;
        video.preload = "none";
        video.setAttribute("aria-hidden", "true");
        video.src = midia.dataset.video;
        midia.appendChild(video);
      }
      midia.classList.add("tocando");
      if (card) card.classList.add("expandido");
      var promessa = video.play();
      if (promessa && promessa.catch) promessa.catch(function () {});
    }
    function parar() {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      midia.classList.remove("tocando");
      if (card) card.classList.remove("expandido");
      if (video) {
        video.pause();
        try {
          video.currentTime = 0;
        } catch (e) {}
      }
    }
    function agendar() {
      // Respiro curto pra não piscar quando o mouse só atravessa a grade.
      if (timer) clearTimeout(timer);
      timer = setTimeout(tocar, 160);
    }
    alvo.addEventListener("mouseenter", agendar);
    alvo.addEventListener("mouseleave", parar);
    midia.addEventListener("focus", tocar);
    midia.addEventListener("blur", parar);
    midia.addEventListener("click", function () {
      if (midia.classList.contains("tocando")) parar();
      else tocar();
    });
    midia.addEventListener("keydown", function (evento) {
      if (evento.key === "Enter" || evento.key === " ") {
        evento.preventDefault();
        if (midia.classList.contains("tocando")) parar();
        else tocar();
      }
    });
  });

  document.querySelectorAll(".botao-copiar").forEach(function (botao) {
    botao.addEventListener("click", function () {
      var codigo = botao.dataset.codigo;
      function feedback() {
        var original = botao.textContent;
        botao.textContent = "Cupom copiado! ✔";
        setTimeout(function () {
          botao.textContent = original;
        }, 2000);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(codigo).then(feedback, feedback);
      } else {
        feedback();
      }
    });
  });
})();
