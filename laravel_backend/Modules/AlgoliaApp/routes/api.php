<?php

use Illuminate\Support\Facades\Route;
use Modules\AlgoliaApp\Http\Controllers\AlgoliaAppController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('algoliaapps', AlgoliaAppController::class)->names('algoliaapp');
});
