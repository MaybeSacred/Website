module PortfolioBalancer

open CommonHtml
open Suave.FunctionalViewEngine
open Types
open System

let ``portfolio balancer`` = {
    Title = "Portfolio Balancer"
    Created = DateTime.Now
    Modified = DateTime(2018, 5, 27)
    Content = textify
        [
            h2 [class' "text-center"] [rawText "Financial Portfolio Balancer"]
            div [id' "root"] []
            script [src "/dist/portfolio-balancer.bundle.js"] []
        ] }

let ``react playground`` = {
    Title = "React-Redux Playground"
    Created = DateTime.Now
    Modified = DateTime(2018, 6, 28)
    Content = textify
        [
            h2 [class' "text-center"] [rawText "All Articles"]
            div [id' "root"] []
            script [src "/dist/app.bundle.js"] []
        ] }

let ``pi website`` = {
    Title = "Smart Home"
    Created = DateTime.Now
    Modified = DateTime(2026, 2, 14)
    Content = textify
        [
            link [
                attr "rel" "stylesheet"
                href "/dist/assets/smart-home.css"
                flag "crossorigin"
                ]
            script [
                src "/dist/assets/index.js"
                attr "type" "module"
                flag "crossorigin"
                ] []
            div [id' "app"] []
        ] }